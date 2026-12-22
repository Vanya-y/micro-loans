"""Local demo provisioning. Run once before starting the server."""
import secrets
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.ledger import append_event
from app.models import User, Wallet
from app.security import hash_password

from upgrade_lending import upgrade, provision_auditor, seed_products

upgrade()
from audit_baseline import baseline
baseline()
folder = Path(__file__).parent / ".local"
folder.mkdir(exist_ok=True)
with SessionLocal() as db:
    email = "issuer@local.demo"
    admin = db.scalar(select(User).filter_by(email=email))
    password_file = folder / "admin-password"
    if not password_file.exists() and admin is None:
        with password_file.open("x") as out:
            out.write(secrets.token_urlsafe(32))
    if admin is None:
        password = password_file.read_text()
        admin = User(name="Local issuer", email=email, role="admin",
                     password_hash=hash_password(password))
        db.add(admin)
        db.flush()
        db.add(Wallet(user_id=admin.id, balance=0))
        append_event(db, "USER_REGISTERED", "user", admin.id, {"user_id": admin.id, "role": "admin"})
        db.commit()
    elif admin.role != "admin":
        raise SystemExit("Issuer email already in use. Refusing to replace credentials.")
    key = folder / "issuer.key"
    if not key.exists():
        with key.open("xb") as out:
            out.write(secrets.token_bytes(32))
provision_auditor()
seed_products()
print("Local demo issuer and auditor ready")
