from types import SimpleNamespace
from app.risk_service import assess


def test_extreme_capacity():
    p = SimpleNamespace(
        monthly_income=10000,
        monthly_debt=0,
        employment_years=9,
        savings_ratio=0.30,
        bill_payment_rate=1,
        topup_regularity=1,
    )
    for debt, amount in [(0, 480000), (100000, 12000)]:
        p.monthly_debt = debt
        result = assess(p, amount, 12)
        assert (
            result["outside"]
            and result["blocked"]
            and result["recommendation"] == "REJECT"
        )


def test_external_attestation(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from app.identity import claim, valid
    from app.config import settings
    from app.underwriting import declared, signed
    from app.ledger import canonical_json

    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes_raw().hex()
    monkeypatch.setattr(settings, "issuer_public_key", public)
    monkeypatch.setattr(settings, "profile_public_key", public)
    u = SimpleNamespace(id=1, name="Test", role="borrower", email="one@example.test")
    signature = key.sign(claim(u).encode()).hex()
    assert valid(u, signature)
    u.role = "lender"
    assert not valid(u, signature)
    p = SimpleNamespace(
        user_id=1,
        monthly_income=10000,
        monthly_debt=1000,
        employment_years=4,
        savings_ratio=0.25,
        bill_payment_rate=0.9,
        topup_regularity=0.9,
        repayment_history="late",
    )
    p.attestation = key.sign(canonical_json(declared(p)).encode()).hex()
    assert signed(p)
    p.monthly_income = 99999
    assert not signed(p)


def test_emi_and_external_outcome_validation(tmp_path):
    from validate_outcomes import evaluate
    from app.risk_service import FEATURES
    import csv
    profile = SimpleNamespace(monthly_income=50000,monthly_debt=5000,employment_years=3,
                bill_payment_rate=.95,topup_regularity=.75,savings_ratio=.18,repayment_history="none")
    low_rate=assess(profile,120000,12,8)["financials"]
    high_rate=assess(profile,120000,12,24)["financials"]
    assert low_rate["emi"]<high_rate["emi"] and low_rate["foir"]<high_rate["foir"]
    path=tmp_path/"observed.csv"
    with path.open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow([k for k,_ in FEATURES]+["default"])
        for rate,r,y in [(8,low_rate,0),(24,high_rate,1)]:
            writer.writerow([.1,r["emi"]/50000,.95,3,.18,.75,0,120000,12,rate,r["emi"],r["foir"],y])
    assert evaluate(path)["rows"]==2
