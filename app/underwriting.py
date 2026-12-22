"""Freeze the evidence used at application time and enforce repayment capacity."""

from decimal import Decimal
from types import SimpleNamespace
from datetime import date
from sqlalchemy import select
from .models import Loan, Repayment
from .identity import check_signature
from .config import settings
from .ledger import canonical_json
from .risk_service import HISTORY


def declared(p):
    return {
        "borrower_id": p.user_id,
        "history": p.repayment_history or "none",
        **{
            key: format(Decimal(getattr(p, key)), ".3f")
            for key in (
                "monthly_income",
                "monthly_debt",
                "employment_years",
                "bill_payment_rate",
                "topup_regularity",
                "savings_ratio",
            )
        },
    }


def signed(p):
    return bool(
        settings.profile_public_key
        and check_signature(
            settings.profile_public_key, p.attestation, canonical_json(declared(p))
        )
    )


def evidence(db, profile):
    rows = db.execute(
        select(Loan, Repayment)
        .join(Repayment)
        .where(Loan.borrower_id == profile.user_id)
        .order_by(Loan.id, Repayment.installment_no)
    ).all()
    obligations = {}
    history = "none"
    for loan, row in rows:
        if row.status in ("PENDING", "MISSED"):
            obligations.setdefault(loan.id, row.amount_due)
        if row.status == "MISSED" or loan.status == "DEFAULTED":
            history = "missed"
        elif history != "missed" and (
            row.status == "LATE"
            or (row.status == "PENDING" and row.due_date < date.today())
        ):
            history = "late"
        elif history == "none" and row.status == "PAID":
            history = "on_time"
    inputs = declared(profile)
    total = sum(obligations.values(), Decimal(0))
    verified = signed(profile)
    if HISTORY[inputs["history"]] > HISTORY[history] or (verified and not rows):
        history = inputs["history"]
    inputs.update(
        internal_debt=str(total),
        effective_debt=str(total + profile.monthly_debt),
        effective_history=history,
        attested=verified,
        signature=profile.attestation if verified else None,
        policy="capacity-v1",
        as_of=date.today().isoformat(),
    )
    return inputs


def effective(inputs):
    values = {
        k: Decimal(inputs[k])
        for k in (
            "monthly_income",
            "employment_years",
            "bill_payment_rate",
            "topup_regularity",
            "savings_ratio",
        )
    }
    return SimpleNamespace(
        **values,
        monthly_debt=Decimal(inputs["effective_debt"]),
        repayment_history=inputs["effective_history"],
    )
