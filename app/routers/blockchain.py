"""Explicitly checkpoint committed MySQL events on local Hardhat."""

import json
from decimal import Decimal
import subprocess
from threading import Lock

from fastapi import Request, APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_roles, get_current_user
from ..serializers import get_loan_for
from ..identity import LOCAL
from ..ledger import verify_chain
from ..models import LedgerEntry, User

router = APIRouter(prefix="/blockchain", tags=["Local blockchain"])
sync_lock = Lock()
STATUS = {
    "LOAN_APPROVED": 1,
    "LOAN_REJECTED": 2,
    "FUNDS_DISBURSED": 3,
    "REPAYMENT_MADE": 4,
    "LOAN_CLOSED": 5,
    "LOAN_DEFAULTED": 6,
    "AGREEMENT_SIGNED": 7,
    "AGREEMENT_ACCEPTED": 8,
    "AGREEMENT_DECLINED": 9,
}


def registry(action, rows=None, *args):
    try:
        result = subprocess.run(
            ["node", "registry.mjs", action, *args],
            cwd=LOCAL.parent,
            input=json.dumps(rows),
            text=True,
            capture_output=True,
            timeout=60,
            check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HTTPException(
            503, "Check Hardhat and the deployed registry before retrying"
        )


def checkpoint(db, action):
    rows = []

    applications = {}

    def cents(amount):
        return str(int(Decimal(str(amount or 0)) * 100))

    def collect(event: LedgerEntry):
        status = STATUS.get(event.event_type, 0)
        row = ["0x" + event.hash, str(event.entity_id) if status else "0", status]
        if event.event_type == "LOAN_APPLIED":
            applications[event.entity_id] = json.loads(event.payload)
        if status:
            data = json.loads(event.payload)
            application = applications.get(data.get("application_id"), {})
            amount = data.get("amount", 0)
            principal = data.get("principal", application.get("amount", 0))
            row.extend(
                [
                    [
                        cents(principal),
                        cents(data.get("annual_rate")),
                        data.get("months", application.get("tenure_months", 0)),
                        cents(data.get("emi_amount")),
                        cents(amount),
                        cents(data.get("total_repayable")),
                        cents(data.get("available", amount)),
                    ],
                    "0x" + data.get("agreement", "0" * 64),
                ]
            )
            if status == 1 and not data.get("requires_signatures"):
                row[2] = 10
        rows.append(row)

    verification = verify_chain(db, on_verified=collect)
    if not verification["valid"]:
        raise HTTPException(409, verification)
    # End the read-only transaction before waiting for local JSON-RPC.
    db.rollback()
    return registry(action, rows)


@router.post("/sync")
def sync(admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    with sync_lock:
        result = checkpoint(db, "sync")
        if not result["valid"]:
            raise HTTPException(409, result)
        return result


@router.get("/verify", dependencies=[Depends(get_current_user)])
def verify(request: Request, db: Session = Depends(get_db)):
    from ..verification import throttle

    throttle("verify-rpc:" + request.client.host, 10)
    return checkpoint(db, "verify")


@router.get("/loans/{loan_id}")
def loan(
    loan_id: int = Path(gt=0, lt=2**64),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_loan_for(db, user, loan_id)
    db.rollback()
    return registry("loan", None, str(loan_id))


@router.post("/workflow")
def workflow(admin: User = Depends(require_roles("admin"))):
    """Run the review on a fresh local contract with the same deployed bytecode."""
    with sync_lock:
        return registry("workflow")
