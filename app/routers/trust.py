from ..storage import ipfs
from hashlib import sha256

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db, retry_deadlock
from ..config import settings
from ..deps import get_current_user, require_roles
from ..identity import credential, claim, issuer, valid, verified
from ..ledger import compute_hash, append_event, canonical_json, verify_chain
from ..models import Document, LedgerEntry, User
from ..serializers import get_application_for

router = APIRouter(tags=["Identity and audit"])
admin = Depends(require_roles("admin"))
participant = Depends(require_roles("borrower", "lender"))
borrower = Depends(require_roles("borrower"))


class Proof(BaseModel):
    signature: str = Field(pattern="^[0-9a-f]{128}$")


class Reference(BaseModel):
    reference: str | None = Field(default=None, pattern=r"^DEMO-[A-Z0-9-]{4,36}$")


@router.post("/identity/{user_id}/issue")
@retry_deadlock
def issue(
    user_id: int,
    body: Reference | None = None,
    operator: User = admin,
    db: Session = Depends(get_db),
):
    """Demo issuer attests the account after manual review."""
    user = db.get(User, user_id, with_for_update=True)
    if not user or user.role not in ("borrower", "lender"):
        raise HTTPException(404, "Borrower or lender not found")
    if settings.issuer_public_key or not settings.demo_mail:
        raise HTTPException(403, "External issuer required")
    if verified(user):
        raise HTTPException(409, "Revoke current proof before replacing it")
    ref = body.reference if body else None
    if not ref:
        raise HTTPException(422, "Enter a unique synthetic DEMO- reference")
    subject = sha256(ref.encode()).hexdigest()
    if db.scalar(
        select(User.id).where(User.subject_ref == subject, User.id != user.id)
    ):
        raise HTTPException(409, "This synthetic identity is already registered")
    user.subject_ref = subject
    user.credential = credential()
    user.kyc_verified = False
    key = issuer()
    payload = claim(user)
    signature = key.sign(payload.encode()).hex()
    user.kyc_signature = signature
    user.kyc_payload = payload
    from sqlalchemy.exc import IntegrityError

    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "Duplicate synthetic identity")
    append_event(
        db,
        "KYC_ISSUED",
        "user",
        user.id,
        {
            "issuer_id": operator.id,
            "proof_hash": sha256(signature.encode()).hexdigest(),
        },
    )
    db.commit()
    return {
        "signature": signature,
        "payload": payload,
        "public_key": key.public_key().public_bytes_raw().hex(),
    }


@router.post("/identity/verify")
@retry_deadlock
def verify_identity(
    proof: Proof, user: User = participant, db: Session = Depends(get_db)
):
    user = db.scalar(
        select(User)
        .filter_by(id=user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not valid(user, proof.signature):
        raise HTTPException(403, "Invalid issuer signature for this account")
    if not verified(user):
        user.kyc_payload = claim(user)
        user.kyc_signature = proof.signature
        user.kyc_verified = True
        append_event(
            db,
            "KYC_VERIFIED",
            "user",
            user.id,
            {"proof_hash": sha256(proof.signature.encode()).hexdigest()},
        )
        db.commit()
    return {"kyc_verified": True}


@router.post("/ledger/simulate-tamper/{entry_id}")
def simulate(entry_id: int, operator: User = admin, db: Session = Depends(get_db)):
    if not db.get(LedgerEntry, entry_id):
        raise HTTPException(404, "Unknown ledger entry")
    return verify_chain(db, simulate_id=entry_id)


def anchor(doc):
    return {"document_id": doc.id, "sha256": doc.sha256_hash, "cid": doc.ipfs_cid}


binary = Body(media_type="application/octet-stream", min_length=1, max_length=2_000_000)


@router.post("/applications/{application_id}/documents", status_code=201)
@retry_deadlock
def upload(
    application_id: int,
    data: bytes = binary,
    user: User = borrower,
    db: Session = Depends(get_db),
):
    application = get_application_for(db, user, application_id)
    if application.status != "RISK_ASSESSED":
        raise HTTPException(409, "Upload before the lender decision")
    cid = ipfs(data).decode().strip()
    db.refresh(application, with_for_update=True)
    if application.status != "RISK_ASSESSED":
        raise HTTPException(409, "The lender has already decided this application")
    doc = Document(
        application_id=application_id,
        file_name="attachment.bin",
        file_path="encrypted://" + cid,
        ipfs_cid=cid,
        sha256_hash=sha256(data).hexdigest(),
    )
    db.add(doc)
    db.flush()
    append_event(db, "DOCUMENT_ADDED", "application", application_id, anchor(doc))
    db.commit()
    return anchor(doc)


def event_valid(event):
    return event.hash == compute_hash(
        event.prev_hash,
        event.event_type,
        event.entity_type,
        event.entity_id,
        event.payload,
        str(event.ts),
    )


def check_lender(user):
    if user.role == "lender" and not verified(user):
        raise HTTPException(403, "Verify lender identity to access documents")


def checked_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Unknown document")
    check_lender(user)
    get_application_for(db, user, doc.application_id)
    event = db.scalar(
        select(LedgerEntry).filter_by(
            entity_type="application",
            entity_id=doc.application_id,
            event_type="DOCUMENT_ADDED",
            payload=canonical_json(anchor(doc)),
        )
    )
    if (
        not event
        or event.payload != canonical_json(anchor(doc))
        or not event_valid(event)
    ):
        raise HTTPException(409, "Document ledger proof invalid")
    return doc


@router.get("/documents/{document_id}")
def download(
    replica: bool = False,
    user: User = Depends(require_roles("borrower", "lender", "admin")),
    doc: Document = Depends(checked_document),
):
    data = ipfs(
        cid=doc.ipfs_cid, replica=replica, legacy=doc.file_path.startswith("ipfs://")
    )
    if sha256(data).hexdigest() != doc.sha256_hash:
        raise HTTPException(409, "Stored document hash mismatch")
    return Response(data, media_type="application/octet-stream")


@router.get("/documents/{document_id}/integrity")
def integrity(doc: Document = Depends(checked_document)):
    actual = sha256(
        ipfs(cid=doc.ipfs_cid, legacy=doc.file_path.startswith("ipfs://"))
    ).hexdigest()
    return {"valid": actual == doc.sha256_hash, "actual": actual, **anchor(doc)}


@router.post("/documents/{document_id}/verify")
def compare(data: bytes = binary, doc: Document = Depends(checked_document)):
    return {"valid": sha256(data).hexdigest() == doc.sha256_hash}


@router.get("/identity/pending")
def pending(operator: User = admin, db: Session = Depends(get_db)):
    users = db.scalars(
        select(User)
        .where(User.role.in_(["borrower", "lender"]))
        .order_by(User.id.desc())
    )
    return [
        {
            "id": u.id,
            "name": u.name,
            "role": u.role,
            "email": u.email,
            "verified": verified(u),
            "issued": bool(u.kyc_signature and valid(u, u.kyc_signature)),
            "credential": u.credential,
        }
        for u in users
    ]


@router.get("/identity/proof")
def proof(user: User = participant):
    return {
        "valid": verified(user),
        "credential": user.credential,
        "issuer": settings.issuer_public_key
        or (
            issuer().public_key().public_bytes_raw().hex()
            if settings.demo_mail
            else "No issuer configured"
        ),
        "signature": user.kyc_signature if valid(user, user.kyc_signature) else None,
        "external": bool(settings.issuer_public_key),
        "payload": claim(user),
    }


@router.get("/applications/{application_id}/documents")
def documents(
    application_id: int,
    user: User = Depends(require_roles("borrower", "lender", "admin", "auditor")),
    db: Session = Depends(get_db),
):
    check_lender(user)
    get_application_for(db, user, application_id)
    from datetime import datetime, timezone
    import json

    times = {
        json.loads(e.payload)["document_id"]: datetime.fromtimestamp(
            float(e.ts), timezone.utc
        )
        for e in db.scalars(
            select(LedgerEntry).filter_by(
                entity_type="application",
                entity_id=application_id,
                event_type="DOCUMENT_ADDED",
            )
        )
    }
    return [
        {
            **anchor(doc),
            "uploaded": times.get(doc.id),
            "encrypted": doc.file_path.startswith("encrypted://"),
        }
        for doc in db.scalars(select(Document).filter_by(application_id=application_id))
    ]


@router.get("/identity/claim")
def unsigned_claim(user: User = participant):
    return {"payload": claim(user)}


@router.post("/identity/{user_id}/revoke")
@retry_deadlock
def revoke(user_id: int, operator: User = admin, db: Session = Depends(get_db)):
    user = db.get(User, user_id, with_for_update=True)
    if not user or user.role not in ("borrower", "lender"):
        raise HTTPException(404, "Participant not found")
    user.credential = {**credential(), "revoked": True}
    user.kyc_signature = user.kyc_payload = None
    user.kyc_verified = False
    append_event(db, "KYC_REVOKED", "user", user.id, {"operator": operator.id})
    db.commit()
    return {"revoked": True}


@router.post("/identity/check")
def check_proof(proof: Proof, user: User = participant):
    return {"valid": valid(user, proof.signature)}


@router.post("/identity/{user_id}/renew")
@retry_deadlock
def renew(user_id: int, operator: User = admin, db: Session = Depends(get_db)):
    user = db.get(User, user_id, with_for_update=True)
    if (
        not settings.issuer_public_key
        or not user
        or user.role not in ("borrower", "lender")
        or verified(user)
    ):
        raise HTTPException(409, "Renewal requires an inactive external credential")
    user.credential = credential()
    user.kyc_signature = user.kyc_payload = None
    user.kyc_verified = False
    append_event(db, "KYC_RENEWAL", "user", user.id, {"operator": operator.id})
    db.commit()
    return {"payload": claim(user)}
