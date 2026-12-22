from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

from app.finance import breakdown, build_schedule


def sample(paid):
    start = date(2026, 1, 31)
    loan = SimpleNamespace(principal=Decimal("100000"), annual_rate=12,
                           tenure_months=24, disbursed_at=datetime(2026, 1, 31),
                           status="REPAYING" if paid else "FUNDED")
    _, plan = build_schedule(loan.principal, 12, 24, start)
    rows = [SimpleNamespace(**r, status="PAID" if i < paid else "PENDING",
                            amount_paid=r["amount_due"] if i < paid else Decimal("0"))
            for i, r in enumerate(plan)]
    return loan, rows, start


def test_principal_split_and_closure():
    loan, rows, today = sample(4)
    summary, parts = breakdown(loan, rows, today)
    assert parts[0]["interest"] == Decimal("1000")
    assert parts[0]["principal"] == Decimal("3707.35")
    quote = summary["quote"]
    assert quote["principal"] == parts[3]["balance"]
    assert quote["fee"] == (quote["principal"] * Decimal(".03")).quantize(Decimal(".01"))
    assert quote["amount"] == quote["principal"] + quote["fee"]
    assert quote["waived"] == sum(part["interest"] for part in parts[4:])
    for i in range(4, 24):
        rows[i].status = "SETTLED"
        rows[i].amount_paid = rows[i].amount_due = parts[i]["principal"] + (quote["fee"] if i == 4 else 0)
    loan.status = "CLOSED"
    summary, parts = breakdown(loan, rows, today)
    assert summary["principal_paid"] == loan.principal
    assert summary["outstanding"] == 0
    assert summary["fees"] == quote["fee"]
    assert summary["waived"] == quote["waived"]
    assert summary["quote"] is None


def test_payoff_requires_current_installments():
    loan, rows, today = sample(0)
    assert breakdown(loan, rows, today)[0]["quote"] is None
    loan, rows, today = sample(1)
    assert breakdown(loan, rows, rows[1].due_date)[0]["quote"] is None
    rows[2].amount_due += 1
    assert breakdown(loan, rows, today)[0]["quote"] is None
