import base64
import io
import secrets
import time

import pyotp
import qrcode
from pydantic import BaseModel
from .. import mfa, verification
from ..security import binding, strong
from fastapi import Request
from pydantic import Field
from fastapi import Form, Response, APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db, retry_deadlock
from ..deps import get_current_user
from ..ledger import append_event
from ..models import User, Wallet
from ..schemas import RegisterRequest, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Auth"])


class Enrollment(BaseModel):
    secret: str
    qr: str
    challenge: str


class Registered(UserOut):
    setup: Enrollment


class LoginResult(TokenOut):
    codes: list[str] | None = None


def begin(db, user, data):
    secret = pyotp.random_base32()
    challenge = secrets.token_urlsafe(32)
    uri = pyotp.TOTP(secret).provisioning_uri(user.email, issuer_name="Credence")
    buf = io.BytesIO()
    qrcode.make(uri).save(buf, format="PNG")
    data.update(
        pending=secret, expires=time.time() + 600, challenge=mfa.digest(challenge)
    )
    mfa.save(db, user, data)
    return Enrollment(
        secret=secret, qr=base64.b64encode(buf.getvalue()).decode(), challenge=challenge
    )


class Delivery(BaseModel):
    email: str = Field(
        pattern=r"^[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+[.][a-zA-Z]{2,}$", max_length=150
    )


@router.post("/email-code")
def deliver(body: Delivery, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    verification.throttle("mail:" + request.client.host, 30, 600)
    existing = db.scalar(select(User).filter_by(email=email))
    if existing and (existing.email != email or mfa.state(existing).get("enabled")):
        return {"sent": True}
    if not existing and email.endswith("@local.demo"):
        raise HTTPException(403, "Reserved account domain")
    verification.send(email, "enroll" if existing else "register")
    return {"sent": True}


@router.post("/logout")
@retry_deadlock
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user = mfa.lock(db, user)
    data = mfa.state(user)
    data["generation"] = secrets.token_hex(16)
    mfa.save(db, user, data)
    return {"revoked": True}


@router.post(
    "/register", response_model=Registered, status_code=status.HTTP_201_CREATED
)
@retry_deadlock
def register(response: Response, body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not strong(body.password):
        raise HTTPException(
            422,
            "Choose a less predictable password of 12-64 characters (72 bytes maximum)",
        )
    if not db.info.get("email_ok"):
        verification.consume(email, "register", body.email_code)
        db.info["email_ok"] = True
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")

    user = User(
        name=body.name.strip(),
        email=email,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    from ..identity import credential
    user.credential=credential()
    user.subject_ref=mfa.digest("account:"+email)
    db.add(user)
    try:
        db.flush()  # gets user.id
        db.add(Wallet(user_id=user.id, balance=0))
        # Ledger stores ids only, never name or email
        append_event(
            db,
            "USER_REGISTERED",
            "user",
            user.id,
            {"user_id": user.id, "role": user.role},
        )
        setup = begin(db, user, {})
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    response.headers["Cache-Control"] = "no-store"
    return Registered(**UserOut.model_validate(user).model_dump(), setup=setup)


@router.post(
    "/login", response_model=LoginResult | Enrollment, response_model_exclude_none=True
)
@retry_deadlock
def login(
    request: Request,
    response: Response,
    workspace: str = Form("", max_length=16),
    challenge: str = Form("", max_length=64),
    code: str = Form("", max_length=64),
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """The form field called 'username' holds the email (needed for the Swagger Authorize button)."""
    email = form.username.strip().lower()
    ip = request.client.host
    lane = "recover:" if len(code.strip()) == 16 or challenge else "sign-in:"
    verification.throttle(lane + "ip:" + ip, 60)
    verification.throttle(lane + "account:" + email, 12)
    verification.throttle(lane + "pair:" + ip + ":" + email, 10)
    user = db.scalar(select(User).filter_by(email=email))
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    if workspace and workspace != user.role:
        raise HTTPException(403, "Choose the workspace assigned to your account.")
    original = user.password_hash
    user = mfa.lock(db, user)
    if original != user.password_hash:
        raise HTTPException(401, "Please sign in again")
    data = mfa.state(user)
    response.headers["Cache-Control"] = "no-store"
    code = code.strip()
    codes = None
    if challenge:
        if data.get("expires", 0) <= time.time() or not secrets.compare_digest(
            data.get("challenge", ""), mfa.digest(challenge)
        ):
            raise HTTPException(403, "Setup expired or replaced. Sign in again.")
        mfa.consume(db, user, data, code, enrolling=True)
        codes = [secrets.token_hex(8) for _ in range(8)]
        data = dict(
            enabled=True,
            generation=secrets.token_hex(16),
            secret=data["pending"],
            last=data["last"],
            backup=[mfa.digest(c) for c in codes],
        )
        append_event(db, "AUTHENTICATOR_ENABLED", "user", user.id, {})
    elif not data.get("enabled"):
        if not code:
            raise HTTPException(
                403, "First sign-in requires an email verification code. Use Send code."
            )
        if not db.info.get("email_ok"):
            verification.consume(user.email, "enroll", code)
            db.info["email_ok"] = True
        return begin(db, user, data)
    elif len(code) == 16:
        mfa.consume(db, user, data, code)
        append_event(db, "AUTHENTICATOR_RECOVERY", "user", user.id, {})
        return begin(db, user, data)
    else:
        mfa.consume(db, user, data, code)
    mfa.save(db, user, data)
    return LoginResult(
        access_token=create_access_token(user.id, user.role, binding(user, data)),
        codes=codes,
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    from ..identity import verified

    result = UserOut.model_validate(user)
    if user.role in ("lender", "borrower"):
        result.kyc_verified = bool(verified(user))
    return result


@router.get("/authenticator")
def status_mfa(user: User = Depends(get_current_user)):
    data = mfa.state(user)
    return {
        "enabled": bool(data.get("enabled")),
        "remaining": len(data.get("backup", [])),
    }
