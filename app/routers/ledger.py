from fastapi import Request, APIRouter, Depends, Query
from sqlalchemy import select, text
from threading import Lock
import time
from sqlalchemy.orm import Session

from ..deps import require_roles
from ..database import get_db
from ..ledger import verify_chain, reconcile
from ..models import LedgerEntry
from ..schemas import LedgerEntryOut, VerifyOut

router = APIRouter(prefix="/ledger", tags=["Ledger"])


_cache_lock = Lock()
_cached = {}


@router.get("/verify", response_model=VerifyOut)
def verify(request: Request, db: Session = Depends(get_db)):
    """Public: anyone can re-check the whole chain."""
    from ..verification import throttle

    throttle("verify-chain:" + request.client.host, 10)
    with _cache_lock:
        head = db.scalar(text("SELECT digest FROM ledger_head WHERE id=1"))
        if head != _cached.get("head") or time.monotonic() >= _cached.get("expires", 0):
            result = verify_chain(db)
            _cached.update(head=head, expires=time.monotonic() + 15, result=result)
        return _cached["result"]


@router.get(
    "",
    dependencies=[Depends(require_roles("admin", "auditor"))],
    response_model=list[LedgerEntryOut],
)
def list_entries(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    q = select(LedgerEntry).order_by(LedgerEntry.id.desc()).limit(limit).offset(offset)
    return db.execute(q).scalars().all()


@router.get(
    "/entity/{entity_type}/{entity_id}",
    dependencies=[Depends(require_roles("admin", "auditor"))],
    response_model=list[LedgerEntryOut],
)
def entity_history(entity_type: str, entity_id: int, db: Session = Depends(get_db)):
    """Every event recorded for one user / application / loan."""
    q = (
        select(LedgerEntry)
        .where(
            LedgerEntry.entity_type == entity_type, LedgerEntry.entity_id == entity_id
        )
        .order_by(LedgerEntry.id)
    )
    return db.execute(q).scalars().all()


@router.get("/reconcile", dependencies=[Depends(require_roles("admin", "auditor"))])
def compare_records(db: Session = Depends(get_db)):
    return reconcile(db)
