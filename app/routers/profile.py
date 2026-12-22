from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db, retry_deadlock
from ..deps import require_roles
from ..models import BorrowerProfile, User
from ..schemas import ProfileIn, ProfileOut

router = APIRouter(prefix="/profile", tags=["Borrower profile"])


@router.get("", response_model=ProfileOut)
def get_profile(user: User = Depends(require_roles("borrower")), db: Session = Depends(get_db)):
    profile = db.get(BorrowerProfile, user.id)
    if profile is None:
        raise HTTPException(404, "No profile yet. Create one with PUT /profile")
    return profile


@router.put("", response_model=ProfileOut)
@retry_deadlock
def save_profile(body: ProfileIn, user: User = Depends(require_roles("borrower")),
                 db: Session = Depends(get_db)):
    """Alternative-data features (synthetic / self-declared) used by the risk model."""
    profile = db.get(BorrowerProfile, user.id) or BorrowerProfile(user_id=user.id)
    for field, value in body.model_dump(exclude={"attestation"}).items():
        setattr(profile, field, value)
    profile.attestation = None
    if body.attestation:
        from ..underwriting import signed
        profile.attestation = body.attestation
        if not signed(profile):
            raise HTTPException(422, "Profile signature invalid")
    db.add(profile)
    db.commit()
    return profile


@router.get("/claim")
def unsigned_profile(user: User = Depends(require_roles("borrower")), db: Session = Depends(get_db)):
    from ..underwriting import declared
    from ..ledger import canonical_json
    return {"payload": canonical_json(declared(get_profile(user,db)))}
