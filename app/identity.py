from hashlib import sha256
import time, secrets
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from .ledger import canonical_json
from .config import settings
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def check_signature(key, signature, payload):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(signature), payload.encode()
        )
        return True
    except (InvalidSignature, TypeError, ValueError):
        return False


LOCAL = Path(__file__).resolve().parents[1] / ".local"


def issuer():
    try:
        return Ed25519PrivateKey.from_private_bytes((LOCAL / "issuer.key").read_bytes())
    except (OSError, ValueError):
        raise HTTPException(503, "Configure the local issuer with setup_demo.py")


def claim(user):
    identity = canonical_json(
        {"name": user.name, "email": user.email, "role": user.role}
    )
    fields = {
        "purpose": "demo-kyc-v1",
        "user_id": user.id,
        "identity_hash": sha256(identity.encode()).hexdigest(),
    }
    meta = getattr(user, "credential", None)
    if meta and not meta.get("legacy"):
        fields.update(
            purpose="credence-v2",
            serial=meta["serial"],
            expires=meta["expires"],
            subject=user.subject_ref,
        )
    return canonical_json(fields)


def credential():
    now = int(time.time())
    return {
        "serial": secrets.token_hex(16),
        "issued": now,
        "expires": now + 365 * 86400,
        "revoked": False,
    }


def valid(user, signature):
    meta = getattr(user, "credential", None)
    if meta and (meta["revoked"] or meta["expires"] <= time.time()):
        return False
    if settings.issuer_public_key:
        return check_signature(settings.issuer_public_key, signature, claim(user))
    if not settings.demo_mail:
        return False
    try:
        issuer().public_key().verify(bytes.fromhex(signature), claim(user).encode())
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def verified(user):
    return (
        user.kyc_verified
        and user.kyc_payload == claim(user)
        and valid(user, user.kyc_signature)
    )
