from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Transaction, Wallet


def _lock_wallets(db: Session, user_ids: list[int]) -> dict[int, Wallet]:
    # Always lock in id order so two transfers can never deadlock each other
    rows = db.execute(select(Wallet).where(Wallet.user_id.in_(user_ids))
                      .order_by(Wallet.user_id).with_for_update()).scalars().all()
    return {w.user_id: w for w in rows}


def deposit(db: Session, user_id: int, amount: Decimal) -> Transaction:
    wallet = _lock_wallets(db, [user_id]).get(user_id)
    if wallet is None:
        raise HTTPException(400, "Wallet not found")
    wallet.balance += amount
    tx = Transaction(from_user=None, to_user=user_id, amount=amount, type="DEPOSIT")
    db.add(tx)
    db.flush()
    return tx


def transfer(db: Session, from_user: int, to_user: int, amount: Decimal,
             tx_type: str, loan_id: int | None = None) -> Transaction:
    wallets = _lock_wallets(db, [from_user, to_user])
    src, dst = wallets.get(from_user), wallets.get(to_user)
    if src is None or dst is None:
        raise HTTPException(400, "Wallet not found")
    if src.balance < amount:
        raise HTTPException(400, "Insufficient wallet balance")
    src.balance -= amount
    dst.balance += amount
    tx = Transaction(from_user=from_user, to_user=to_user, amount=amount, type=tx_type, loan_id=loan_id)
    db.add(tx)
    db.flush()
    return tx
