from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings
import os
from pathlib import Path
from dotenv import dotenv_values


def runtime_credentials():
    path = Path(__file__).resolve().parents[1] / ".local" / "runtime.env"
    if os.environ.get("CREDENCE_RUNTIME") == "1" and path.exists():
        values = dotenv_values(path)
        return values["DB_USER"], values["DB_PASSWORD"]
    return settings.db_user, settings.db_password


username, password = runtime_credentials()

# URL.create handles special characters in the password safely
DATABASE_URL = URL.create(
    "mysql+pymysql",
    username=username,
    password=password,
    host=settings.db_host,
    port=settings.db_port,
    database=settings.db_name,
    query={"charset": "utf8mb4"},
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    isolation_level="READ COMMITTED",
    pool_size=15,
    max_overflow=25,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def retry_deadlock(fn):
    """Retry a rolled-back MySQL transaction, never a successful commit."""
    from functools import wraps
    import random
    import time
    from sqlalchemy.exc import OperationalError
    from fastapi import HTTPException

    @wraps(fn)
    def wrapped(*args, **kwargs):
        db = kwargs.get("db") or args[-1]
        for attempt in range(4):
            try:
                return fn(*args, **kwargs)
            except OperationalError as exc:
                if exc.orig.args[0] != 1213 or db.info.get("committed"):
                    raise
                db.rollback()
                if attempt == 3:
                    raise HTTPException(503, "Please retry the transaction")
                time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))

    return wrapped


from sqlalchemy import event
from sqlalchemy.orm import Session


@event.listens_for(Session, "after_commit")
def committed(db):
    db.info["committed"] = True
