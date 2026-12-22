"""Migrate only pre-agreement approvals after independently checking the old prefix."""

from app.database import SessionLocal
from app.routers.blockchain import registry
from app.ledger import verify_chain
import json

with SessionLocal() as db:
    old = []

    def collect(e):
        if e.event_type == "LOAN_APPROVED" and not json.loads(e.payload).get(
            "requires_signatures"
        ):
            old.append("0x" + e.hash)

    if not verify_chain(db, on_verified=collect)["valid"]:
        raise RuntimeError("Invalid ledger")
    db.rollback()
    print(registry("deploy", old, "--migration"))
