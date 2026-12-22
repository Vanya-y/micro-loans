"""Change one local demo password interactively."""
import argparse
from getpass import getpass
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User
from app.security import hash_password, verify_password

ACCOUNTS = {"auditor": "auditor@local.demo", "admin": "issuer@local.demo", "lender": "lender@local.demo",
            "borrower": "borrower@local.demo"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ACCOUNTS)
    role = parser.parse_args().role
    email = ACCOUNTS[role]
    path = Path(__file__).resolve().parent / ".local" / (role + "-password")
    new = getpass("New password for " + email + ": ")
    from app.security import strong
    if not strong(new):
        raise SystemExit("Use a strong password with 12 to 64 characters and at most 72 UTF-8 bytes.")
    if new != getpass("Confirm new password: "):
        raise SystemExit("Passwords did not match. Nothing changed.")
    hashed = hash_password(new)
    with SessionLocal() as db:
        user = db.scalar(select(User).filter_by(email=email, role=role).with_for_update())
        if not user:
            raise SystemExit("Demo account missing.")
        old = path.read_bytes()
        if verify_password(new, user.password_hash):
            raise SystemExit("Choose a different password.")
        user.password_hash = hashed
        db.flush()
        try:
            path.write_bytes(new.encode())
            db.commit()
        except Exception:
            path.write_bytes(old)
            raise
    print("Password updated for", email)


if __name__ == "__main__":
    main()
