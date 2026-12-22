"""Provision a separate, randomly named local MySQL runtime account."""

import secrets
from pathlib import Path
from app.database import engine
from app.config import settings
import re

if __name__ == "__main__":
    name = settings.db_name
    if not re.fullmatch(r"[a-zA-Z0-9_]+", name):
        raise SystemExit("Invalid schema name")
    username = "credence_" + secrets.token_hex(6)
    password = secrets.token_urlsafe(32)
    account = f"'{username}'@'localhost'"
    dest = Path(".local/runtime.env")
    with dest.open("x") as out:
        out.write(f"DB_USER={username}\nDB_PASSWORD={password}\n")
    with engine.begin() as c:
        c.exec_driver_sql(f"CREATE USER {account} IDENTIFIED BY %s", (password,))
        for table in (
            "users",
            "ledger",
            "ledger_head",
            "wallets",
            "loan_applications",
            "loans",
            "transactions",
            "repayments",
            "risk_assessments",
            "documents",
            "loan_products",
            "borrower_profiles",
        ):
            grants = (
                "SELECT,INSERT"
                if table in ("ledger", "transactions", "risk_assessments", "documents")
                else "SELECT,INSERT,UPDATE"
            )
            if table == "ledger_head":
                grants = "SELECT,UPDATE"
            c.exec_driver_sql(f"GRANT {grants} ON `{name}`.`{table}` TO {account}")
    print("Use .local/runtime.env for runtime DB credentials")
