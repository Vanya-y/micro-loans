"""Tamper-evident ledger: every entry's hash covers the previous entry's hash."""

from collections.abc import Callable
import hashlib
import json
import time
from decimal import Decimal

from sqlalchemy import select, text, event
from sqlalchemy.orm import Session

from .models import LedgerEntry

GENESIS_HASH = "0" * 64


def canonical_json(payload: dict) -> str:
    """Deterministic JSON string. This exact text is stored AND hashed."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def compute_hash(
    prev_hash: str,
    event_type: str,
    entity_type: str,
    entity_id: int,
    payload: str,
    ts: str,
) -> str:
    data = json.dumps([prev_hash, event_type, entity_type, int(entity_id), payload, ts])
    return hashlib.sha256(data.encode()).hexdigest()


def append_event(
    db: Session, event_type: str, entity_type: str, entity_id: int, payload: dict
) -> LedgerEntry:
    """
    Adds one event to the chain. It only flushes; the CALLER commits, so the
    business change and its ledger entry are saved together or not at all.
    Never put personal data in the payload: store ids and hashes only.
    """
    mysql = db.get_bind().dialect.name == "mysql"
    if mysql:
        prev_hash = db.scalar(
            text("SELECT digest FROM ledger_head WHERE id=1 FOR UPDATE")
        )
        if not prev_hash:
            raise RuntimeError("Missing ledger head")
    else:
        prev_hash = (
            db.scalar(select(LedgerEntry.hash).order_by(LedgerEntry.id.desc()).limit(1))
            or GENESIS_HASH
        )

    payload_str = canonical_json(payload)
    ts = f"{time.time():.6f}"
    entry = LedgerEntry(
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        payload=payload_str,
        prev_hash=prev_hash,
        hash=compute_hash(
            prev_hash, event_type, entity_type, entity_id, payload_str, ts
        ),
        ts=Decimal(ts),
    )
    db.add(entry)
    db.flush()
    if mysql:
        db.execute(
            text("UPDATE ledger_head SET digest=:digest WHERE id=1"),
            {"digest": entry.hash},
        )
    return entry


def verify_chain(
    db: Session,
    simulate_id: int | None = None,
    *,
    on_verified: Callable[[LedgerEntry], None] | None = None,
) -> dict:
    """Re-computes every hash from the start and reports the first broken entry."""
    query = (
        select(LedgerEntry).order_by(LedgerEntry.id).execution_options(yield_per=256)
    )
    mysql = db.get_bind().dialect.name == "mysql"
    if mysql:
        head = db.scalar(text("SELECT digest FROM ledger_head WHERE id=1 FOR SHARE"))
        tail = db.scalar(
            select(LedgerEntry.hash).order_by(LedgerEntry.id.desc()).limit(1)
        )
        if (tail or GENESIS_HASH) != head:
            return {
                "valid": False,
                "reason": "Ledger head mismatch",
                "first_invalid_id": None,
                "entries_checked": 0,
            }
    with db.execute(query) as result:
        return _verify_entries(result.scalars(), simulate_id, on_verified)


def _verify_entries(entries, simulate_id, on_verified):
    prev = GENESIS_HASH
    count = 0
    for count, e in enumerate(entries, start=1):
        if e.prev_hash != prev:
            return {
                "valid": False,
                "entries_checked": count,
                "first_invalid_id": e.id,
                "reason": "link to previous entry is broken (a row was deleted, inserted or changed)",
            }
        payload = e.payload + " " if e.id == simulate_id else e.payload
        expected = compute_hash(
            prev, e.event_type, e.entity_type, e.entity_id, payload, str(e.ts)
        )
        if e.hash != expected:
            return {
                "valid": False,
                "entries_checked": count,
                "first_invalid_id": e.id,
                "original_hash": e.hash, "modified_hash": expected,
                "reason": "entry content does not match its hash (the row was edited)",
            }
        if on_verified:
            on_verified(e)
        prev = e.hash
    return {
        "valid": True,
        "entries_checked": count,
        "first_invalid_id": None,
        "reason": None,
    }


# Commit a digest of the DB representation (including server rounding and defaults).
from .models import (
    Wallet,
    Loan,
    Repayment,
    RiskAssessment,
    LoanApplication,
    Transaction,
)

TRACKED = (Wallet, Loan, Repayment, RiskAssessment, LoanApplication, Transaction)


def fingerprint(row):
    columns = dict(row)
    if columns.get("agreement") is None:
        columns.pop("agreement",None)
    return hashlib.sha256(
        json.dumps(columns, default=str, sort_keys=True).encode()
    ).hexdigest()


def snapshot(db, keys=None):
    result = {}
    for model in TRACKED:
        table = model.__table__
        pk = list(table.primary_key)[0]
        query = select(table)
        if keys is not None:
            ids = [key for kind, key in keys if kind is model]
            if not ids:
                continue
            query = query.where(pk.in_(ids))
        for row in db.execute(query).mappings():
            result[f"{table.name}/{row[pk]}"] = fingerprint(row)
    return result


@event.listens_for(Session, "after_flush")
def track_rows(db, ctx):
    if db.get_bind().dialect.name == "mysql":
        for row in list(db.new) + list(db.dirty):
            if isinstance(row, TRACKED) and db.is_modified(row):
                key = list(row.__table__.primary_key)[0].name
                db.info.setdefault("changed", set()).add((type(row), getattr(row, key)))


@event.listens_for(Session, "after_rollback")
def discard(db):
    db.info.pop("changed", None)


@event.listens_for(Session, "before_commit")
def seal(db):
    if db.get_bind().dialect.name != "mysql":
        return
    db.flush()
    keys = db.info.pop("changed", None)
    if keys:
        append_event(db, "ROW_DIGESTS", "audit", 0, snapshot(db, keys))


def reconcile(db):
    db.execute(text("SELECT digest FROM ledger_head WHERE id=1 FOR SHARE"))
    expected = {}

    def collect(entry):
        if entry.event_type in ("ROW_DIGESTS", "AUDIT_BASELINE"):
            expected.update(json.loads(entry.payload))

    report = verify_chain(db, on_verified=collect)
    actual = snapshot(db)
    differences = sorted(
        k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k)
    )
    return {
        **report,
        "valid": report["valid"] and not differences,
        "differences": differences,
    }
