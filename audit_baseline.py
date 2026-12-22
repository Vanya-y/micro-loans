"""Run once during an offline upgrade after checking legacy records."""

from sqlalchemy import text
from app.database import SessionLocal
from app.ledger import append_event, snapshot, verify_chain


def baseline():
    with SessionLocal.begin() as db:
        db.execute(text("SELECT digest FROM ledger_head WHERE id=1 FOR UPDATE"))
        if db.scalar(
            text("SELECT COUNT(*) FROM ledger WHERE event_type='AUDIT_BASELINE'")
        ):
            return
        if not verify_chain(db)["valid"]:
            raise RuntimeError("Ledger invalid")
        rows = list(snapshot(db).items())
        for i in range(0, max(1, len(rows)), 300):
            append_event(db, "AUDIT_BASELINE", "audit", 0, dict(rows[i : i + 300]))


if __name__ == "__main__":
    baseline()
