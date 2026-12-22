from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db, retry_deadlock
from ..deps import require_roles
from ..models import Transaction, User, Wallet
from ..schemas import DepositIn, TransactionOut, WalletOut
from ..wallet_service import deposit

router = APIRouter(prefix="/wallet", tags=["Wallet (simulated money)"])


def _wallet_out(db: Session, user: User) -> WalletOut:
    wallet = db.get(Wallet, user.id)
    txs = db.execute(select(Transaction)
                     .where(or_(Transaction.from_user == user.id, Transaction.to_user == user.id))
                     .order_by(Transaction.id.desc()).limit(50)).scalars().all()
    return WalletOut(balance=wallet.balance, transactions=[TransactionOut.model_validate(t) for t in txs])


@router.get("", response_model=WalletOut)
def my_wallet(user: User = Depends(require_roles("borrower", "lender", "admin")), db: Session = Depends(get_db)):
    return _wallet_out(db, user)


@router.post("/deposit", response_model=WalletOut)
@retry_deadlock
def top_up(body: DepositIn, user: User = Depends(require_roles("lender", "borrower")), db: Session = Depends(get_db)):
    """Simulated top-up. No real money exists in this system."""
    deposit(db, user.id, body.amount)
    db.commit()
    db.refresh(db.get(Wallet, user.id))
    return _wallet_out(db, user)
