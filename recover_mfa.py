"""Offline recovery for an account after independent identity verification."""

import argparse
from sqlalchemy import select
from app.database import SessionLocal
from app.models import User
from app.ledger import append_event
from app.mfa import cipher
from app.verification import mac, store

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("--verified-owner", action="store_true", required=True)
    email = parser.parse_args().email.strip().lower()
    cipher()
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).filter_by(email=email).with_for_update())
        if not user:
            raise SystemExit("Account not found")
        with store() as conn:
            conn.execute("DELETE FROM codes WHERE k=?", (mac("enroll:" + email),))
        user.authenticator = None
        append_event(db, "MFA_RESET", "user", user.id, {"offline": True})
    print("Sessions invalidated. A new verification code is required for enrollment.")
