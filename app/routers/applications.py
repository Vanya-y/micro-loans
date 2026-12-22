from typing import Literal

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import loan_service
from ..database import get_db, retry_deadlock
from ..deps import get_current_user, require_roles
from ..models import Loan, LoanApplication, RiskAssessment, User
from ..schemas import ApplicationOut, ApplyIn, DecisionIn, LedgerEntryOut, LoanOut, ProfileIn, RiskOut
from ..serializers import application_out, get_application_for, serialize_application

router = APIRouter(prefix="/applications", tags=["Applications"])


@router.post("/preview", response_model=RiskOut)
def preview(
    profile: ProfileIn,
    application: ApplyIn,
    user: User = Depends(require_roles("borrower")),
    db: Session = Depends(get_db),
):
    from ..models import BorrowerProfile
    from ..products import snapshot
    from ..underwriting import evidence

    draft = BorrowerProfile(user_id=user.id, **profile.model_dump())
    inputs = evidence(db, draft)
    if profile.attestation and not inputs["attested"]:
        raise HTTPException(422, "Profile signature invalid")
    terms = snapshot(db, application.product_id, application.product_version,
                     application.amount, application.tenure_months)
    result = loan_service.assess_request(
        inputs, draft, application.amount, application.tenure_months, terms
    )
    return {**result, "financials": inputs["financials"]}


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
@retry_deadlock
def apply(
    body: ApplyIn,
    user: User = Depends(require_roles("borrower")),
    db: Session = Depends(get_db),
):
    """Apply for a loan. The AI risk assessment runs instantly and is returned with its reasons."""
    app = loan_service.apply_for_loan(
        db,
        user,
        body.amount,
        body.tenure_months,
        body.purpose,
        body.product_id,
        body.product_version,
    )
    db.commit()
    return serialize_application(db, app)


def _visible_applications(user: User):
    latest = (
        select(RiskAssessment.id)
        .where(RiskAssessment.application_id == LoanApplication.id)
        .correlate(LoanApplication)
        .order_by(RiskAssessment.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    q = (
        select(LoanApplication, RiskAssessment, Loan.id)
        .outerjoin(RiskAssessment, RiskAssessment.id == latest)
        .outerjoin(Loan, Loan.application_id == LoanApplication.id)
        .order_by(LoanApplication.id.desc())
    )
    if user.role == "borrower":
        q = q.where(LoanApplication.borrower_id == user.id)
    elif user.role == "lender":
        q = q.where(
            (LoanApplication.status == "RISK_ASSESSED") | (Loan.lender_id == user.id)
        )
    return q


@router.get("", response_model=list[ApplicationOut])
def list_applications(
    status_filter: str | None = Query(None, alias="status"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = _visible_applications(user).limit(100)
    if status_filter:
        q = q.where(LoanApplication.status == status_filter)
    return [application_out(app, risk, loan_id) for app, risk, loan_id in db.execute(q)]


@router.get("/{application_id}", response_model=ApplicationOut)
def get_application(
    application_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        _visible_applications(user).where(LoanApplication.id == application_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Application not found")
    return application_out(*row)


class EvidenceRequest(BaseModel):
    category: Literal["income", "repayment", "purpose"]


@router.post("/{application_id}/request-info")
@retry_deadlock
def request_info(
    application_id: int,
    body: EvidenceRequest,
    user: User = Depends(require_roles("lender")),
    db: Session = Depends(get_db),
):
    from ..ledger import append_event
    from ..models import LedgerEntry

    loan_service.require_signed_lender(user)
    app = db.get(LoanApplication, application_id, with_for_update=True)
    if app is None or app.status != "RISK_ASSESSED":
        raise HTTPException(409, "Only pending applications can receive requests")
    last = db.scalar(
        select(LedgerEntry.event_type)
        .filter_by(entity_type="application", entity_id=application_id)
        .where(LedgerEntry.event_type.in_(["INFO_REQUESTED", "DOCUMENT_ADDED"]))
        .order_by(LedgerEntry.id.desc()).limit(1)
    )
    if last == "INFO_REQUESTED":
        raise HTTPException(409, "Evidence already requested. Refresh the application.")
    event = append_event(db, "INFO_REQUESTED", "application", application_id,
                         {"category": body.category, "lender_id": user.id})
    event_id = event.id
    db.commit()
    return {"event_id": event_id}


@router.post("/{application_id}/decision", response_model=LoanOut)
@retry_deadlock
def decide(
    application_id: int,
    body: DecisionIn,
    user: User = Depends(require_roles("lender")),
    db: Session = Depends(get_db),
):
    """Lender approves (with an interest rate) or rejects. The AI only recommends; the lender decides."""
    loan = loan_service.decide(
        db, user, application_id, body.approve, body.annual_rate, body.note
    )
    db.commit()
    return loan


@router.get("/{application_id}/history", response_model=list[LedgerEntryOut])
def history(
    application_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_application_for(db, user, application_id)
    return loan_service.history_for_application(db, application_id)


@router.get("/{application_id}/evidence")
def evidence(
    application_id: int,
    user: User = Depends(require_roles("admin", "auditor", "borrower")),
    db: Session = Depends(get_db),
):
    from ..ledger import canonical_json
    from ..models import LedgerEntry
    from hashlib import sha256
    import json

    get_application_for(db, user, application_id)
    inputs = db.scalar(
        select(RiskAssessment.inputs)
        .filter_by(application_id=application_id)
        .order_by(RiskAssessment.id.desc())
        .limit(1)
    )
    event = db.scalar(
        select(LedgerEntry)
        .filter_by(
            entity_id=application_id,
            entity_type="application",
            event_type="RISK_SCORED",
        )
        .order_by(LedgerEntry.id.desc())
        .limit(1)
    )
    if not inputs or not event:
        raise HTTPException(404, "No stored inputs for this legacy application")
    return {
        "inputs": inputs,
        "matches": sha256(canonical_json(inputs).encode()).hexdigest()
        == json.loads(event.payload).get("inputs_hash"),
    }
