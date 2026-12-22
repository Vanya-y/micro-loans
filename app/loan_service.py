"""Loan lifecycle. Each step changes data AND writes a ledger event in the same DB transaction.
Callers commit; if anything raises, the whole step (including its ledger entry) is rolled back."""

from datetime import date, datetime
from hashlib import sha256
from .ledger import canonical_json
from .underwriting import effective, evidence
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from . import finance, risk_service
from .config import settings
from .ledger import append_event
from .models import (
    BorrowerProfile,
    LedgerEntry,
    Loan,
    LoanApplication,
    Repayment,
    RiskAssessment,
    User,
)
from .state_machine import InvalidTransition, assert_transition
from .wallet_service import transfer


def _move(current: str, new: str) -> None:
    try:
        assert_transition(current, new)
    except InvalidTransition as e:
        raise HTTPException(409, str(e))


def _m(x: Decimal) -> str:
    return f"{x:.2f}"


def _lock_loan(db: Session, loan_id: int) -> Loan:
    loan = db.execute(
        select(Loan).where(Loan.id == loan_id).with_for_update()
    ).scalar_one_or_none()
    if loan is None:
        raise HTTPException(404, "Loan not found")
    return loan


# 1. Borrower applies -> instant AI risk assessment
def assess_request(inputs, profile, amount, tenure_months, terms):
    """Apply the same model and policy to previews and submitted applications."""
    result = risk_service.assess(
        effective(inputs), amount, tenure_months, terms["annual_rate"] if terms else 12
    )
    inputs["financials"] = {**result["financials"], "estimated": terms is None}
    inputs.update(outside=result["outside"], blocked=result["blocked"])
    if terms:
        installment = finance.emi(amount, Decimal(terms["annual_rate"]), tenure_months)
        inputs["installment"] = str(installment)
        if (
            installment + Decimal(inputs["effective_debt"]) >= profile.monthly_income
            or installment > profile.monthly_income / 2
        ):
            result.update(blocked=True, risk_band="HIGH", recommendation="REJECT")
            inputs["blocked"] = True
    flags = []
    if result["blocked"]:
        flags.append("Approval blocked by repayment capacity policy")
    if result["outside"]:
        flags.append("Outside model training range: " + ", ".join(result["outside"]))
    if not inputs["attested"]:
        flags.append("Self-reported profile. Verify evidence before approval.")
        if result["recommendation"] == "APPROVE":
            result["recommendation"] = "REVIEW"
    for i, flag in enumerate(flags):
        result["explanation"].insert(
            i,
            {
                "feature": "policy" + str(i),
                "text": flag,
                "value": "",
                "impact": "",
                "direction": "review",
            },
        )
    result["explanation_hash"] = sha256(
        canonical_json(result["explanation"]).encode()
    ).hexdigest()
    return result


def apply_for_loan(
    db: Session,
    borrower: User,
    amount: Decimal,
    tenure_months: int,
    purpose: str | None,
    product_id: int | None = None,
    product_version: int | None = None,
) -> LoanApplication:
    from .products import snapshot
    from .identity import verified

    if settings.require_kyc and not verified(borrower):
        raise HTTPException(403, "KYC verification is required before applying")
    db.scalar(select(User.id).filter_by(id=borrower.id).with_for_update())
    from sqlalchemy import text

    recent = db.scalar(
        select(func.count())
        .select_from(LoanApplication)
        .where(
            LoanApplication.borrower_id == borrower.id,
            LoanApplication.created_at >= text("CURRENT_TIMESTAMP - INTERVAL 1 DAY"),
        )
    )
    if recent >= 5:
        raise HTTPException(429, "Maximum five applications per 24 hours")
    profile = db.get(BorrowerProfile, borrower.id)
    if profile is None:
        raise HTTPException(400, "Complete your financial profile first (PUT /profile)")

    terms = snapshot(db, product_id, product_version, amount, tenure_months)
    inputs = evidence(db, profile)
    inputs.update(
        amount=str(amount),
        tenure=tenure_months,
        product=terms,
        model=risk_service.MODEL_VERSION,
    )
    app = LoanApplication(
        product_terms=terms,
        repayment_history=inputs["effective_history"],
        borrower_id=borrower.id,
        amount=amount,
        tenure_months=tenure_months,
        purpose=purpose,
        status="APPLIED",
    )
    db.add(app)
    db.flush()
    append_event(
        db,
        "LOAN_APPLIED",
        "application",
        app.id,
        {
            "application_id": app.id,
            "borrower_id": borrower.id,
            "amount": _m(amount),
            "tenure_months": tenure_months,
            "product": terms,
        },
    )

    result = assess_request(inputs, profile, amount, tenure_months, terms)
    db.add(
        RiskAssessment(
            application_id=app.id,
            inputs=inputs,
            risk_score=result["risk_score"],
            risk_band=result["risk_band"],
            recommendation=result["recommendation"],
            explanation_json=result["explanation"],
            model_version=result["model_version"],
        )
    )
    _move(app.status, "RISK_ASSESSED")
    app.status = "RISK_ASSESSED"
    append_event(
        db,
        "RISK_SCORED",
        "application",
        app.id,
        {
            "application_id": app.id,
            "risk_score": str(result["risk_score"]),
            "risk_band": result["risk_band"],
            "model_version": result["model_version"],
            "inputs_hash": sha256(canonical_json(inputs).encode()).hexdigest(),
            "explanation_hash": result["explanation_hash"],
        },
    )
    return app


def require_signed_lender(lender):
    from .identity import verified

    if settings.require_kyc and not verified(lender):
        raise HTTPException(403, "Verify lender identity before deciding or funding")


# 2. Lender approves or rejects
def decide(
    db: Session,
    lender: User,
    application_id: int,
    approve: bool,
    annual_rate: Decimal | None,
    note: str | None,
) -> Loan:
    require_signed_lender(lender)
    app = db.execute(
        select(LoanApplication)
        .where(LoanApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app is None:
        raise HTTPException(404, "Application not found")
    new_status = "APPROVED" if approve else "REJECTED"
    _move(app.status, new_status)

    if approve:
        if app.product_terms:
            fixed = Decimal(app.product_terms["annual_rate"])
            if annual_rate is not None and annual_rate != fixed:
                raise HTTPException(422, "Use the agreed product interest rate")
            annual_rate = fixed
        if annual_rate is None:
            raise HTTPException(422, "annual_rate is required to approve")
        rate, emi_amount = (
            annual_rate,
            finance.emi(app.amount, annual_rate, app.tenure_months),
        )
    else:
        if not note or not note.strip():
            raise HTTPException(422, "Rejection reason required in note")
        note = note.strip()
        rate, emi_amount = Decimal("0.00"), Decimal("0.00")

    if approve:
        check_capacity(db, app, emi_amount)
        if not app.product_terms and rate != 12:
            inputs = evidence(db, db.get(BorrowerProfile, app.borrower_id))
            r = risk_service.assess(
                effective(inputs), app.amount, app.tenure_months, rate
            )
            if r["blocked"]:
                raise HTTPException(409, "Final terms exceed repayment capacity")
            inputs.update(
                amount=str(app.amount),
                tenure=app.tenure_months,
                model=r["model_version"],
                financials={**r["financials"], "estimated": False},
                blocked=False,
                outside=r["outside"],
            )
            reco = (
                "REVIEW"
                if r["recommendation"] == "APPROVE" and not inputs["attested"]
                else r["recommendation"]
            )
            db.add(
                RiskAssessment(
                    application_id=app.id,
                    inputs=inputs,
                    risk_score=r["risk_score"],
                    risk_band=r["risk_band"],
                    recommendation=reco,
                    explanation_json=r["explanation"],
                    model_version=r["model_version"],
                )
            )
            append_event(
                db,
                "RISK_SCORED",
                "application",
                app.id,
                {
                    "application_id": app.id,
                    "inputs_hash": sha256(canonical_json(inputs).encode()).hexdigest(),
                    "risk_score": str(r["risk_score"]),
                    "risk_band": r["risk_band"],
                    "explanation_hash": r["explanation_hash"],
                    "model_version": r["model_version"],
                },
            )

    loan = Loan(
        application_id=app.id,
        borrower_id=app.borrower_id,
        lender_id=lender.id,
        principal=app.amount,
        annual_rate=rate,
        tenure_months=app.tenure_months,
        emi_amount=emi_amount,
        status=new_status,
        decision_note=note,
        decided_at=datetime.now(),
    )
    app.status = new_status
    db.add(loan)
    db.flush()
    append_event(
        db,
        "LOAN_APPROVED" if approve else "LOAN_REJECTED",
        "loan",
        loan.id,
        {
            "loan_id": loan.id,
            "application_id": app.id,
            "lender_id": lender.id,
            "principal": _m(app.amount),
            "months": app.tenure_months,
            "requires_signatures": approve,
            "annual_rate": _m(rate),
            "emi_amount": _m(emi_amount),
        },
    )
    if approve:
        from .agreements import draft

        draft(db, loan)
    return loan


# 3. Lender disburses (simulated transfer) and the repayment schedule is generated
def disburse(db: Session, lender: User, loan_id: int) -> Loan:
    require_signed_lender(lender)
    loan = _lock_loan(db, loan_id)
    if loan.lender_id != lender.id:
        raise HTTPException(
            403, "Only the lender who approved this loan can disburse it"
        )
    _move(loan.status, "FUNDED")
    app = db.get(LoanApplication, loan.application_id)

    from .agreements import require_signed
    from .identity import verified

    if not verified(db.get(User, loan.borrower_id)):
        raise HTTPException(403, "Borrower credential expired or revoked")
    require_signed(loan)
    check_capacity(db, app, loan.emi_amount)
    transfer(db, lender.id, loan.borrower_id, loan.principal, "DISBURSEMENT", loan.id)
    from .models import Wallet

    reserve = db.get(Wallet, lender.id).balance + loan.principal
    _, rows = finance.build_schedule(
        loan.principal, loan.annual_rate, loan.tenure_months, date.today()
    )
    for r in rows:
        db.add(
            Repayment(
                loan_id=loan.id,
                installment_no=r["installment_no"],
                due_date=r["due_date"],
                amount_due=r["amount_due"],
                amount_paid=Decimal("0.00"),
                status="PENDING",
            )
        )
    loan.status = app.status = "FUNDED"
    loan.disbursed_at = datetime.now()
    total = sum((r["amount_due"] for r in rows), Decimal("0.00"))
    append_event(
        db,
        "FUNDS_DISBURSED",
        "loan",
        loan.id,
        {
            "loan_id": loan.id,
            "amount": _m(loan.principal),
            "available": _m(reserve),
            "installments": len(rows),
            "first_due_date": rows[0]["due_date"].isoformat(),
            "total_repayable": _m(total),
            "scheduled_interest": _m(total - loan.principal),
            "emi": _m(loan.emi_amount),
        },
    )
    return loan


# 4. Borrower repays the next installment
def repay(
    db: Session, borrower: User, loan_id: int, amount: Decimal | None = None
) -> Loan:
    loan = _lock_loan(db, loan_id)
    if loan.borrower_id != borrower.id:
        raise HTTPException(404, "Loan not found")
    if loan.status not in ("FUNDED", "REPAYING"):
        raise HTTPException(
            409, f"Loan is {loan.status}; only funded loans can be repaid"
        )
    app = db.get(LoanApplication, loan.application_id)

    inst = db.execute(
        select(Repayment)
        .where(Repayment.loan_id == loan.id, Repayment.status == "PENDING")
        .order_by(Repayment.installment_no)
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()
    if inst is None:
        raise HTTPException(409, "No pending installments")

    if amount is not None and amount != inst.amount_due:
        raise HTTPException(422, "Pay exactly the next installment amount")
    transfer(db, borrower.id, loan.lender_id, inst.amount_due, "REPAYMENT", loan.id)
    from .models import Wallet

    available = db.get(Wallet, borrower.id).balance + inst.amount_due
    _, plan = finance.build_schedule(loan.principal, loan.annual_rate, loan.tenure_months, date.today())
    part = plan[inst.installment_no - 1]
    inst.amount_paid = inst.amount_due
    inst.status = "PAID" if date.today() <= inst.due_date else "LATE"
    inst.paid_at = datetime.now()

    if loan.status == "FUNDED":
        _move(loan.status, "REPAYING")
        loan.status = app.status = "REPAYING"
    append_event(
        db,
        "REPAYMENT_MADE",
        "loan",
        loan.id,
        {
            "loan_id": loan.id,
            "available": _m(available),
            "installment_no": inst.installment_no,
            "amount": _m(inst.amount_due),
            "principal_paid": _m(part["principal"]),
            "interest_paid": _m(part["interest"]),
            "outstanding": _m(part["balance"]),
            "status": inst.status,
        },
    )

    db.flush()
    pending = db.scalar(
        select(Repayment.id)
        .filter_by(loan_id=loan.id, status="PENDING")
        .order_by(Repayment.installment_no)
        .limit(1)
        .with_for_update()
    )
    if pending is None:
        _move(loan.status, "CLOSED")
        loan.status = app.status = "CLOSED"
        append_event(db, "LOAN_CLOSED", "loan", loan.id, {"loan_id": loan.id})
    return loan


def payoff(db, borrower, loan_id, body):
    """Settle the remaining principal in one wallet transfer after quote confirmation."""
    loan = _lock_loan(db, loan_id)
    if loan.borrower_id != borrower.id:
        raise HTTPException(404, "Loan not found")
    if loan.status != "REPAYING":
        raise HTTPException(409, "Early closure requires an active loan and one paid EMI")
    rows = db.scalars(select(Repayment).filter_by(loan_id=loan.id)
                      .order_by(Repayment.installment_no).with_for_update()).all()
    summary, parts = finance.breakdown(loan, rows, date.today())
    quote = summary["quote"]
    if not quote or body.amount != quote["amount"] or body.paid_count != quote["paid_count"]:
        raise HTTPException(409, "Payoff changed or unavailable. Refresh and review the remaining EMIs.")
    _move(loan.status, "CLOSED")
    tx = transfer(db, borrower.id, loan.lender_id, quote["amount"], "REPAYMENT", loan.id)
    from .models import Wallet
    available = db.get(Wallet, borrower.id).balance + quote["amount"]
    now = datetime.now()
    # Allocate one payment across the remaining rows. Record the fee only once.
    for i in range(body.paid_count, len(rows)):
        row = rows[i]
        fee = quote["fee"] if i == body.paid_count else Decimal(0)
        row.amount_due = row.amount_paid = parts[i]["principal"] + fee
        row.status, row.paid_at = "SETTLED", now
    loan.status = db.get(LoanApplication, loan.application_id).status = "CLOSED"
    append_event(db, "LOAN_CLOSED", "loan", loan.id, {
        "loan_id": loan.id, "early": True, "transaction_id": tx.id,
        "principal": _m(quote["principal"]), "fee": _m(quote["fee"]),
        "fee_percent": finance.PAYOFF_PERCENT, "interest_waived": _m(quote["waived"]),
        "amount": _m(quote["amount"]), "available": _m(available),
        "paid_installments": body.paid_count,
    })
    return loan


# Audit trail for one application and its loan
def history_for_application(db: Session, application_id: int) -> list[LedgerEntry]:
    loan_ids = select(Loan.id).where(Loan.application_id == application_id)
    q = (
        select(LedgerEntry)
        .where(
            or_(
                and_(
                    LedgerEntry.entity_type == "application",
                    LedgerEntry.entity_id == application_id,
                ),
                and_(
                    LedgerEntry.entity_type == "loan",
                    LedgerEntry.entity_id.in_(loan_ids),
                ),
            )
        )
        .order_by(LedgerEntry.id)
    )
    return db.execute(q).scalars().all()


def check_capacity(db, app, payment):
    db.scalar(select(User.id).filter_by(id=app.borrower_id).with_for_update())
    inputs = db.scalar(
        select(RiskAssessment.inputs)
        .filter_by(application_id=app.id)
        .order_by(RiskAssessment.id.desc())
        .limit(1)
    )
    profile = db.get(BorrowerProfile, app.borrower_id)
    if not profile:
        raise HTTPException(409, "Financial profile required")
    current = evidence(db, profile)
    if (settings.profile_public_key or not settings.demo_mail) and (
        not inputs or not inputs["attested"] or not current["attested"]
    ):
        raise HTTPException(409, "Signed financial evidence required")
    for info in (inputs, current):
        if not info:
            continue
        income, debt = Decimal(info["monthly_income"]), Decimal(info["effective_debt"])
        if (
            info.get("blocked")
            or payment + debt >= income
            or payment > income / 2
            or debt > income * Decimal(".7")
        ):
            raise HTTPException(409, "Loan exceeds repayment capacity")
