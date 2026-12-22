"""Idempotent upgrade of an existing smart_lending MySQL database."""
import secrets
from pathlib import Path

from sqlalchemy import inspect, select

from app.database import SessionLocal, engine
from app.ledger import append_event
from app.models import User
from app.security import hash_password


def upgrade():
    from upgrade_payoff import upgrade as upgrade_payoff
    upgrade_payoff()
    from cryptography.fernet import Fernet
    key = Path(__file__).parent / ".local" / "authenticator.key"
    key.parent.mkdir(exist_ok=True)
    with engine.begin() as conn:
        schema = inspect(conn)
        if not any(c["name"] == "authenticator" for c in schema.get_columns("users")):
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN authenticator TEXT NULL")
        if not key.exists():
            if conn.exec_driver_sql("SELECT 1 FROM users WHERE authenticator IS NOT NULL LIMIT 1").first():
                raise RuntimeError("Restore .local/authenticator.key from backup")
            with key.open("xb") as f:
                f.write(Fernet.generate_key())
        conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS ledger_head (id TINYINT PRIMARY KEY, digest CHAR(64) NOT NULL) ENGINE=InnoDB")
        conn.exec_driver_sql("INSERT IGNORE INTO ledger_head SELECT 1,COALESCE((SELECT hash FROM ledger ORDER BY id DESC LIMIT 1),REPEAT('0',64))")
        for action in ("UPDATE", "DELETE"):
            name = "protect_ledger_" + action.lower()
            if not conn.exec_driver_sql("SELECT 1 FROM information_schema.triggers WHERE trigger_schema=DATABASE() AND trigger_name=%s", (name,)).first():
                conn.exec_driver_sql(f"CREATE TRIGGER {name} BEFORE {action} ON ledger FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Append only ledger'")
        if not any(c["name"] == "inputs" for c in schema.get_columns("risk_assessments")):
            conn.exec_driver_sql("ALTER TABLE risk_assessments ADD COLUMN inputs JSON NULL")
        if not any(c["name"] == "attestation" for c in schema.get_columns("borrower_profiles")):
            conn.exec_driver_sql("ALTER TABLE borrower_profiles ADD COLUMN attestation TEXT NULL")
        for table,column,sql in [("users","credential","JSON NULL"),("users","subject_ref","VARCHAR(64) UNIQUE NULL"),("loans","agreement","JSON NULL")]:
            if not any(c["name"]==column for c in schema.get_columns(table)):
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {sql}")
        conn.exec_driver_sql("""UPDATE users SET credential=JSON_OBJECT('serial',UUID(),'issued',UNIX_TIMESTAMP(),'expires',UNIX_TIMESTAMP()+31536000,'revoked',0,'legacy',1)
                                     WHERE credential IS NULL AND kyc_signature IS NOT NULL""")
        doc_key=key.parent/"documents.key"
        if not doc_key.exists():
            if conn.exec_driver_sql("SELECT 1 FROM loans WHERE agreement IS NOT NULL LIMIT 1").first() or conn.exec_driver_sql("SELECT 1 FROM documents WHERE file_path LIKE 'encrypted%%' LIMIT 1").first():
                raise RuntimeError("Restore .local/documents.key")
            with doc_key.open("xb") as out:
                out.write(Fernet.generate_key())
        role = next(c for c in schema.get_columns("users") if c["name"] == "role")
        if "auditor" not in role["type"].enums:
            if role["type"].enums != ["borrower", "lender", "admin"]:
                raise RuntimeError("Unexpected users.role definition")
            conn.exec_driver_sql("ALTER TABLE users MODIFY role ENUM('borrower','lender','admin','auditor') NOT NULL DEFAULT 'borrower'")
        for table in ("borrower_profiles", "loan_applications"):
            if not any(c["name"] == "repayment_history" for c in schema.get_columns(table)):
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN repayment_history VARCHAR(16) NULL")
        if not any(c["name"] == "product_terms" for c in schema.get_columns("loan_applications")):
            conn.exec_driver_sql("ALTER TABLE loan_applications ADD COLUMN product_terms JSON NULL")
        conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS loan_products (
            id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(80) NOT NULL UNIQUE, min_amount DECIMAL(15,2) NOT NULL,
            max_amount DECIMAL(15,2) NOT NULL, min_months SMALLINT NOT NULL,
            max_months SMALLINT NOT NULL, annual_rate DECIMAL(5,2) NOT NULL,
            active BOOLEAN NOT NULL DEFAULT TRUE, version INT NOT NULL DEFAULT 1,
            CHECK (min_amount > 0 AND max_amount BETWEEN min_amount AND 1000000),
            CHECK (min_months >= 1 AND max_months BETWEEN min_months AND 60),
            CHECK (annual_rate > 0 AND annual_rate <= 60)) ENGINE=InnoDB""")


def provision_auditor():
    path = Path(__file__).parent / ".local" / "auditor-password"
    path.parent.mkdir(exist_ok=True)
    with SessionLocal() as db:
        email = "auditor@local.demo"
        user = db.scalar(select(User).filter_by(email=email))
        if user:
            if user.role != "auditor":
                raise RuntimeError("Existing auditor email or credentials conflict")
            return
        if not path.exists():
            with path.open("x") as out:
                out.write(secrets.token_urlsafe(24))
        user = User(name="Demo Auditor", role="auditor", email=email,
                    password_hash=hash_password(path.read_text()))
        db.add(user)
        db.flush()
        append_event(db, "USER_REGISTERED", "user", user.id, {"user_id": user.id, "role": user.role})
        db.commit()


def seed_products():
    from app.routers.products import Terms, create
    from app.models import LoanProduct
    with SessionLocal() as db:
        admin = db.scalar(select(User).filter_by(email="issuer@local.demo", role="admin"))
        if not admin or db.scalar(select(LoanProduct.id).limit(1)):
            return
        for name, limit, months, rate in [
            ("Personal loan", 100000, 24, 12),
            ("Education loan", 500000, 60, 8),
            ("Business loan", 1000000, 48, 10.5),
        ]:
            create(Terms(name=name, min_amount=1000, max_amount=limit,
                         min_months=3, max_months=months, annual_rate=rate), admin, db)


if __name__ == "__main__":
    upgrade()
    provision_auditor()
    seed_products()
    print("Schema and auditor ready")
