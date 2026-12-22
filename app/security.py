from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings


def strong(password):
    return (12 <= len(password) <= 64 and len(password.encode()) <= 72 and len(set(password)) >= 6
            and password.casefold() not in {"password1234","123456789012","qwertyuiop12","password123!"})


def binding(user, data):
    import hmac
    return hmac.digest(settings.jwt_secret.encode(),
                       (user.password_hash + ":" + data["generation"]).encode(), "sha256").hex()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    if len(password.encode()) > 72:
        return False
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # e.g. placeholder hashes such as 'CHANGE_ME'
        return False


def create_access_token(user_id: int, role: str, generation: str = "") -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode({"sub": str(user_id), "role": role, "generation": generation, "exp": expire},
                      settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
