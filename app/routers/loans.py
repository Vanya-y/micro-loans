from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import loan_service
from ..database import get_db, retry_deadlock
from ..deps import get_current_user, require_roles
from ..models import Loan, User
from ..schemas import PayoffRequest, DepositIn, LedgerEntryOut, LoanDetailOut, LoanOut
from ..serializers import get_loan_for, serialize_loan_detail

router = APIRouter(prefix="/loans", tags=["Loans"])


@router.get("", response_model=list[LoanOut])
def list_loans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Loan).order_by(Loan.id.desc()).limit(100)
    if user.role == "borrower":
        q = q.where(Loan.borrower_id == user.id)
    elif user.role == "lender":
        q = q.where(Loan.lender_id == user.id)
    return db.execute(q).scalars().all()


@router.get("/{loan_id}", response_model=LoanDetailOut)
def get_loan(
    loan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return serialize_loan_detail(db, get_loan_for(db, user, loan_id))


@router.post("/{loan_id}/disburse", response_model=LoanDetailOut)
@retry_deadlock
def disburse(
    loan_id: int,
    user: User = Depends(require_roles("lender")),
    db: Session = Depends(get_db),
):
    """Simulated transfer from the lender's wallet to the borrower's; generates the repayment schedule."""
    loan = loan_service.disburse(db, user, loan_id)
    db.commit()
    return serialize_loan_detail(db, loan)


@router.post("/{loan_id}/repay", response_model=LoanDetailOut)
@retry_deadlock
def repay(
    loan_id: int,
    body: DepositIn | None = None,
    user: User = Depends(require_roles("borrower")),
    db: Session = Depends(get_db),
):
    """Pays the next pending installment from the borrower's wallet."""
    loan = loan_service.repay(db, user, loan_id, body.amount if body else None)
    db.commit()
    return serialize_loan_detail(db, loan)


@router.post("/{loan_id}/payoff", response_model=LoanDetailOut)
@retry_deadlock
def payoff(
    loan_id: int,
    body: PayoffRequest,
    user: User = Depends(require_roles("borrower")),
    db: Session = Depends(get_db),
):
    loan = loan_service.payoff(db, user, loan_id, body)
    db.commit()
    return serialize_loan_detail(db, loan)


@router.get("/{loan_id}/history", response_model=list[LedgerEntryOut])
def history(
    loan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    loan = get_loan_for(db, user, loan_id)
    return loan_service.history_for_application(db, loan.application_id)


from fastapi import HTTPException, Response
from pydantic import BaseModel, Field
from .. import agreements
from ..identity import verified
from ..ledger import reconcile
from ..models import Repayment


class Signature(BaseModel):
    digest: str = Field(pattern="^[0-9a-f]{64}$")
    key: str | None = Field(None, pattern="^04[0-9a-f]{128}$")
    signature: str | None = Field(None, pattern="^[0-9a-f]{128}$")
    decline: bool = False


@router.post("/{loan_id}/agreement/prepare")
@retry_deadlock
def prepare(
    loan_id: int,
    user: User = Depends(require_roles("lender")),
    db: Session = Depends(get_db),
):
    loan = loan_service._lock_loan(db, loan_id)
    if (
        not verified(user)
        or loan.lender_id != user.id
        or loan.status != "APPROVED"
        or loan.agreement
    ):
        raise HTTPException(409, "Only an unsigned legacy approval can be prepared")
    agreements.draft(db, loan)
    db.commit()
    return loan.agreement


@router.post("/{loan_id}/agreement/sign")
@retry_deadlock
def sign(
    loan_id: int,
    body: Signature,
    user: User = Depends(require_roles("lender", "borrower")),
    db: Session = Depends(get_db),
):
    loan = loan_service._lock_loan(db, loan_id)
    if not verified(user) or getattr(loan, user.role + "_id") != user.id:
        raise HTTPException(403, "Current identity and loan ownership required")
    agreements.sign(db, loan, user.role, body)
    if loan.agreement["state"] == "DECLINED":
        from ..models import LoanApplication

        db.get(LoanApplication, loan.application_id).status = loan.status = "REJECTED"
        loan.decision_note = "Borrower declined the agreement"
    db.commit()
    return loan.agreement


@router.get("/{loan_id}/agreement")
def pdf(
    loan_id: int,
    user: User = Depends(require_roles("borrower", "lender", "admin")),
    db: Session = Depends(get_db),
):
    loan = get_loan_for(db, user, loan_id)
    if user.role == "lender" and not verified(user):
        raise HTTPException(403, "Current lender identity required")
    return Response(agreements.read_pdf(loan), media_type="application/pdf")


@router.get("/{loan_id}/certificate")
def certificate(
    loan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    loan = get_loan_for(db, user, loan_id)
    if loan.status != "CLOSED":
        raise HTTPException(409, "Loan not closed")
    rows = db.scalars(select(Repayment).filter_by(loan_id=loan.id)).all()
    if len(rows) != loan.tenure_months or any(
        r.amount_due != r.amount_paid for r in rows
    ):
        raise HTTPException(409, "Incomplete repayments")
    summary = serialize_loan_detail(db, loan).breakdown
    return Response(
        agreements.render(
            "Loan closure certificate",
            [
                f"Loan #{loan.id}   Borrower #{loan.borrower_id}   Lender #{loan.lender_id}",
                f"Principal INR {loan.principal}   Total repaid INR {sum(r.amount_paid for r in rows)}",
                f"Interest paid INR {summary['interest_paid']}   Early closure fee INR {summary['fees']}",
                f"Future interest waived INR {summary['waived']}",
                f"Closed on {max(r.paid_at for r in rows).date()}   Balance INR 0.00",
                "Agreement digest",
                (loan.agreement or {}).get("sha256", "Legacy loan"),
            ],
        ),
        media_type="application/pdf",
    )


@router.get("/{loan_id}/audit")
def audit(
    loan_id: int,
    user: User = Depends(require_roles("admin", "auditor")),
    db: Session = Depends(get_db),
):
    loan = get_loan_for(db, user, loan_id)
    result = reconcile(db)
    events = loan_service.history_for_application(db, loan.application_id)
    return Response(
        agreements.render(
            "Loan audit report",
            [
                f"Loan #{loan.id}   Status {loan.status}    Principal INR {loan.principal}",
                f"Database reconciliation valid {result['valid']}    Entries checked {result['entries_checked']}",
                *[f"#{e.id}  {e.event_type}   {e.hash[:24]}..." for e in events],
            ],
        ),
        media_type="application/pdf",
    )
