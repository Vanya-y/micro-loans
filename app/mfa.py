"""Account-bound TOTP enrollment and replay protection. Lock the user before updates."""

import json
import secrets
import time
from hashlib import sha256

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from .identity import LOCAL
from .models import User


from functools import lru_cache
from .config import settings


@lru_cache(maxsize=4)
def cached_cipher(folder, backup):
    from pathlib import Path

    path = folder / "authenticator.key"
    if not path.exists() and backup:
        path = Path(backup)
    return Fernet(path.read_bytes())


def cipher():
    try:
        return cached_cipher(LOCAL, settings.auth_key_backup)
    except (ValueError, OSError):
        raise HTTPException(503, "Authenticator key unavailable")


def state(user):
    if user.authenticator is None:
        return {}
    try:
        data = json.loads(cipher().decrypt(user.authenticator.encode()))
        if data["uid"] != user.id:
            raise InvalidToken
        return data
    except InvalidToken:
        raise HTTPException(503, "Cannot read authenticator settings")


def save(db, user, data):
    data["uid"] = user.id
    user.authenticator = cipher().encrypt(json.dumps(data).encode()).decode()
    db.commit()


def lock(db, user):
    return db.scalar(
        select(User)
        .filter_by(id=user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def digest(code):
    return sha256(code.encode()).hexdigest()


def consume(db, user, data, code, *, enrolling=False):
    now = int(time.time())
    if (
        now < data.get("blocked", 0)
        and len(code) != 16
        and (not enrolling or not data.get("enabled"))
    ):
        raise HTTPException(
            429, "Too many attempts. Use a recovery code or wait five minutes."
        )
    if not code:
        raise HTTPException(403, "Enter your authenticator or recovery code.")
    step = now // 30
    totp = pyotp.TOTP(data["pending" if enrolling else "secret"])
    match = next(
        (
            n
            for n in (step, step - 1, step + 1)
            if (enrolling or n > data.get("last", -1))
            and secrets.compare_digest(totp.at(n * 30).encode(), code.encode())
        ),
        None,
    )
    recovery = digest(code.lower())
    if match is not None:
        data["last"] = match
    elif not enrolling and recovery in data.get("backup", []):
        data["backup"].remove(recovery)
    else:
        if len(code) == 16 and not enrolling:
            raise HTTPException(403, "Invalid or used recovery code")
        if now < data.get("blocked", 0):
            raise HTTPException(429, "Too many attempts")
        data["failures"] = data.get("failures", 0) + 1
        if data["failures"] >= 5:
            data.update(blocked=now + 300, failures=0)
        save(db, user, data)
        raise HTTPException(403, "Invalid or used code. Try a fresh code.")
    data["failures"] = 0
