"""Recovery always requires both mailbox control and the enrolled authenticator."""

import secrets
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from ..models import User, Loan, Repayment
from ..database import get_db
from ..deps import require_roles
from ..security import strong, hash_password, verify_password
from ..ledger import append_event
from .. import verification, mfa
from .auth import Delivery

router = APIRouter(tags=["Account security"])


class Reset(Delivery):
    code: str = Field(pattern="^[0-9]{8}$")
    otp: str = Field(pattern="^[0-9]{6}$")
    password: str = Field(min_length=12, max_length=64)


@router.post("/auth/reset-code")
def reset_code(body: Delivery, request: Request, db: Session = Depends(get_db)):
    verification.throttle("reset:" + request.client.host, 10, 600)
    email = body.email.lower()
    u = db.scalar(select(User).filter_by(email=email))
    if u and u.email == email and mfa.state(u).get("enabled"):
        verification.send(email, "reset")
    return {"requested": True}


@router.post("/auth/reset")
def reset(body: Reset, request: Request, db: Session = Depends(get_db)):
    verification.throttle("reset-confirm:" + request.client.host, 10, 600)
    email = body.email.lower()
    if not strong(body.password):
        raise HTTPException(422, "Choose a stronger password")
    verification.consume(email, "reset", body.code)
    u = db.scalar(select(User).filter_by(email=email).with_for_update())
    if not u or u.email != email or not mfa.state(u).get("enabled"):
        raise HTTPException(403, "Invalid account")
    if verify_password(body.password, u.password_hash):
        raise HTTPException(422, "Choose a different password")
    data = mfa.state(u)
    mfa.consume(db, u, data, body.otp)
    u.password_hash = hash_password(body.password)
    data["generation"] = secrets.token_hex(16)
    append_event(db, "PASSWORD_CHANGED", "user", u.id, {"channel": "email+mfa"})
    mfa.save(db, u, data)
    return {"reset": True}


@router.get("/notifications")
def notifications(
    user: User = Depends(require_roles("borrower")), db: Session = Depends(get_db)
):
    today = date.today()
    rows = db.scalars(
        select(Repayment)
        .join(Loan)
        .where(
            Loan.borrower_id == user.id,
            Repayment.status.in_(["PENDING", "MISSED"]),
            Repayment.due_date <= today + timedelta(days=7),
        )
        .order_by(Repayment.due_date)
        .limit(30)
    )
    return [
        {
            "loan": r.loan_id,
            "amount": str(r.amount_due),
            "due": r.due_date,
            "days": (r.due_date - today).days,
        }
        for r in rows
    ]
