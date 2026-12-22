from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.ledger import GENESIS_HASH, compute_hash, verify_chain
from app.models import LedgerEntry, Loan, LoanApplication, RiskAssessment
from app.routers import blockchain
from app.routers.applications import get_application, list_applications


@pytest.fixture
def storage():
    engine = create_engine("sqlite://")
    for model in (LoanApplication, Loan, RiskAssessment, LedgerEntry):
        model.__table__.create(engine)
    calls = []
    event.listen(engine, "before_cursor_execute", lambda *args: calls.append(args[2]))
    with Session(engine) as db:
        yield db, calls


def test_application_query_and_visibility(storage):
    db, calls = storage
    for i in range(1, 12):
        db.add(LoanApplication(id=i, borrower_id=i, amount=1000, tenure_months=6,
                               status="APPROVED" if i <= 2 else "RISK_ASSESSED"))
    for i in [1, 2]:
        db.add(Loan(id=10+i, application_id=i, borrower_id=i, lender_id=100+i, principal=1000,
                    annual_rate=12, tenure_months=6, emi_amount=173, status="APPROVED"))
        db.add(RiskAssessment(id=i, application_id=1, risk_score=.1, risk_band="LOW",
                              recommendation="APPROVE", model_version=str(i), explanation_json=[]))
    db.commit()
    calls.clear()
    rows = list_applications(None, SimpleNamespace(id=101, role="lender"), db)
    assert len(calls) == 1
    assert [r.id for r in rows] == [*range(11, 2, -1), 1]
    assert rows[-1].risk.model_version == "2" and rows[-1].loan_id == 11
    calls.clear()
    assert get_application(1, SimpleNamespace(id=101, role="lender"), db) == rows[-1]
    assert len(calls) == 1
    with pytest.raises(HTTPException) as denied:
        get_application(2, SimpleNamespace(id=101, role="lender"), db)
    assert denied.value.status_code == 404
    assert rows[0].risk is None and rows[0].loan_id is None
    assert [r.id for r in list_applications(None, SimpleNamespace(id=2, role="borrower"), db)] == [2]
    assert len(list_applications("APPROVED", SimpleNamespace(id=0, role="admin"), db)) == 2


def test_checkpoint_single_pass_and_tamper(storage, monkeypatch):
    db, calls = storage
    assert verify_chain(db)["entries_checked"] == 0
    prev = GENESIS_HASH
    for i in range(1, 300):
        digest = compute_hash(prev, "PROFILE", "user", i, "{}", "1.000000")
        db.add(LedgerEntry(id=i, event_type="PROFILE", entity_type="user", entity_id=i,
                           payload="{}", ts=Decimal("1.000000"), prev_hash=prev, hash=digest))
        prev = digest
    db.commit()
    calls.clear()
    sent = []
    monkeypatch.setattr(blockchain, "registry", lambda action, rows: sent.append(rows))
    blockchain.checkpoint(db, "verify")
    assert len(calls) == 1 and len(sent[0]) == 299
    assert sent[0][-1][0] == "0x" + prev
    assert verify_chain(db, simulate_id=257)["first_invalid_id"] == 257
    db.get(LedgerEntry, 1).payload = "changed"
    db.commit()
    with pytest.raises(HTTPException) as err:
        blockchain.checkpoint(db, "sync")
    assert err.value.status_code == 409 and len(sent) == 1


def test_product_terms_version_and_pause(storage, monkeypatch):
    from app.models import LoanProduct
    from app.products import Terms, Update, snapshot
    from app.routers import products
    from app.loan_service import decide

    db, _ = storage
    LoanProduct.__table__.create(db.get_bind())
    admin = SimpleNamespace(id=99)
    terms = Terms(name="Study", min_amount=1000, max_amount=50000, min_months=3,
                  max_months=12, annual_rate=8)
    product = LoanProduct(id=7, **terms.model_dump())
    db.add(product)
    db.commit()
    locked = snapshot(db, 7, 1, 12000, 6)
    for amount, months in [(999, 6), (50001, 6), (2000, 13)]:
        with pytest.raises(HTTPException) as err:
            snapshot(db, 7, 1, amount, months)
        assert err.value.status_code == 422
    db.add(LoanApplication(id=2, borrower_id=1, amount=12000, tenure_months=6,
                           status="RISK_ASSESSED", product_terms=locked))
    monkeypatch.setattr(products, "append_event", lambda *args: None)
    update = Update(**{**terms.model_dump(), "version":1, "annual_rate":15, "active":False})
    products.update(7, update, admin, db)
    assert not products.catalog(SimpleNamespace(role="borrower"), db)
    with pytest.raises(HTTPException):
        snapshot(db, 7, 2, 12000, 6)
    with pytest.raises(HTTPException):
        products.update(7, update, admin, db)
    assert Decimal(db.get(LoanApplication, 2).product_terms["annual_rate"]) == 8
    monkeypatch.setattr("app.loan_service.require_signed_lender", lambda user: None)
    with pytest.raises(HTTPException) as err:
        decide(db, SimpleNamespace(id=8), 2, True, Decimal("15"), "test")
    assert err.value.status_code == 422
