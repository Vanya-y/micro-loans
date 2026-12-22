"""Scheduled overdue processing and optional chain synchronization."""

import os

os.environ["CREDENCE_RUNTIME"] = "1"
import argparse
import time
import logging
from datetime import date, timedelta
from sqlalchemy import select
from app.database import SessionLocal
from app.models import Loan, LoanApplication, Repayment
from app.loan_service import _move
from app.ledger import append_event
from app.routers.blockchain import checkpoint


def overdue(today):
    with SessionLocal() as db:
        ids = db.scalars(
            select(Loan.id).where(Loan.status.in_(["FUNDED", "REPAYING"]))
        ).all()
    for uid in ids:
        with SessionLocal.begin() as db:
            loan = db.get(Loan, uid, with_for_update=True)
            if loan.status not in ("FUNDED", "REPAYING"):
                continue
            rows = db.scalars(
                select(Repayment).filter_by(loan_id=uid).with_for_update()
            ).all()
            late = [
                r
                for r in rows
                if r.status == "PENDING" and r.due_date <= today - timedelta(days=90)
            ]
            if late:
                target = "DEFAULTED"
                for row in late:
                    row.status = "MISSED"
            elif len(rows) == loan.tenure_months and all(
                r.status in ("PAID", "LATE") and r.amount_paid == r.amount_due
                for r in rows
            ):
                target = "CLOSED"
            else:
                continue
            _move(loan.status, target)
            loan.status = db.get(LoanApplication, loan.application_id).status = target
            append_event(
                db, "LOAN_" + target, "loan", uid, {"loan_id": uid, "date": str(today)}
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--loop", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            overdue(date.today())
            if args.sync:
                with SessionLocal() as db:
                    result = checkpoint(db, "sync")
                    if not result["valid"]:
                        raise RuntimeError(result)
        except Exception:
            if not args.loop:
                raise
            logging.exception("Maintenance failed")
        if not args.loop:
            break
        time.sleep(300)
