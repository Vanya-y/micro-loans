from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Loan, LoanApplication, Repayment, RiskAssessment, User
from .schemas import ApplicationOut, LoanDetailOut, LoanOut, RepaymentOut, RiskOut


def serialize_application(db: Session, app: LoanApplication) -> ApplicationOut:
    ra = db.execute(select(RiskAssessment).where(RiskAssessment.application_id == app.id)
                    .order_by(RiskAssessment.id.desc()).limit(1)).scalar_one_or_none()
    loan_id = db.scalar(select(Loan.id).where(Loan.application_id == app.id)) if app.status not in ("APPLIED", "RISK_ASSESSED") else None
    return application_out(app, ra, loan_id)


def application_out(app: LoanApplication, ra: RiskAssessment | None, loan_id: int | None) -> ApplicationOut:
    risk = None
    if ra:
        risk = RiskOut(financials=(ra.inputs or {}).get("financials"), risk_score=ra.risk_score, risk_band=ra.risk_band, recommendation=ra.recommendation,
                       explanation=ra.explanation_json, model_version=ra.model_version)
    return ApplicationOut(repayment_history=app.repayment_history, product_terms=app.product_terms, loan_id=loan_id, id=app.id, borrower_id=app.borrower_id, amount=app.amount,
                          tenure_months=app.tenure_months, purpose=app.purpose, status=app.status,
                          created_at=app.created_at, risk=risk)


def serialize_loan_detail(db: Session, loan: Loan) -> LoanDetailOut:
    reps = db.execute(select(Repayment).where(Repayment.loan_id == loan.id)
                      .order_by(Repayment.installment_no)).scalars().all()
    total = sum((r.amount_due for r in reps), Decimal("0.00"))
    remaining = sum((r.amount_due for r in reps if r.status in ("PENDING","MISSED")), Decimal("0.00"))
    from datetime import date
    from .finance import breakdown
    summary, parts = breakdown(loan, reps, date.today())
    return LoanDetailOut(breakdown=summary, **LoanOut.model_validate(loan).model_dump(),
                         schedule=[RepaymentOut(**details, **{key: getattr(r,key) for key in
                            ("installment_no","due_date","amount_due","amount_paid","status","paid_at")})
                            for r, details in zip(reps, parts)],
                         total_repayable=total, amount_remaining=remaining)


def get_application_for(db: Session, user: User, application_id: int) -> LoanApplication:
    app = db.get(LoanApplication, application_id)
    if app is None or (user.role == "borrower" and app.borrower_id != user.id):
        raise HTTPException(404, "Application not found")
    if user.role == "lender" and app.status != "RISK_ASSESSED":
        own = db.scalar(select(Loan.id).filter_by(application_id=application_id, lender_id=user.id))
        if not own:
            raise HTTPException(404, "Application not found")
    return app


def get_loan_for(db: Session, user: User, loan_id: int) -> Loan:
    loan = db.get(Loan, loan_id)
    allowed = loan is not None and (
        user.role in ("admin", "auditor") or loan.borrower_id == user.id or loan.lender_id == user.id)
    if not allowed:
        raise HTTPException(404, "Loan not found")
    return loan
