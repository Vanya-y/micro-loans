"""Extend the repayment status enum without changing existing rows."""
from app.database import engine


def upgrade():
    with engine.begin() as conn:
        current = conn.exec_driver_sql("SHOW COLUMNS FROM repayments LIKE 'status'").one()[1]
        if "'SETTLED'" in current:
            return
        if current != "enum('PENDING','PAID','LATE','MISSED')":
            raise RuntimeError("Unexpected repayment status schema")
        conn.exec_driver_sql("""
            ALTER TABLE repayments MODIFY status
            ENUM('PENDING','PAID','LATE','MISSED','SETTLED')
            COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'PENDING'
        """)


def upgrade_registry():
    """Check the local registry, stage a new deployment and replay the verified ledger."""
    import json
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path
    from uuid import uuid4
    from app.database import SessionLocal
    from app.ledger import reconcile
    from app.routers.blockchain import checkpoint

    active = Path(".local/registry-finance.json")
    if os.getenv("REGISTRY_FILE") or os.getenv("REGISTRY_CHAIN_ID", "31337") != "31337":
        raise RuntimeError("Upgrade the configured custom registry separately")
    if os.getenv("REGISTRY_RPC", "http://127.0.0.1:8545") != "http://127.0.0.1:8545":
        raise RuntimeError("Only the loopback demo chain can be upgraded here")
    if not active.exists() or any(entry.get("name") == "earlyPayoff"
                                  for entry in json.loads(active.read_text())["abi"]):
        return
    with SessionLocal() as db:
        if not reconcile(db)["valid"]:
            raise RuntimeError("Database reconciliation failed")
        previous = checkpoint(db, "verify")
        if previous.get("first_mismatch"):
            raise RuntimeError("Registry prefix mismatch")
        stage = active.with_name("payoff-" + uuid4().hex + ".json")
        os.environ["REGISTRY_FILE"] = str(stage.resolve())
        try:
            subprocess.run([sys.executable, "deploy_registry.py"], check=True)
            synced = checkpoint(db, "sync")
            checked = checkpoint(db, "verify")
            if not synced["valid"] or not checked["valid"] or checked["anchored"] < previous["anchored"]:
                raise RuntimeError("Registry replay failed")
            backup = active.with_name("registry-before-payoff-" + uuid4().hex + ".json")
            shutil.copy2(active, backup)
            stage.replace(active)
            print("Verified", checked["anchored"], "events. Previous deployment saved at", backup)
        finally:
            os.environ.pop("REGISTRY_FILE", None)


if __name__ == "__main__":
    upgrade()
    upgrade_registry()
