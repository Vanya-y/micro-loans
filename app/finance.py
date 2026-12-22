"""EMI and repayment-schedule maths. All money is Decimal, rounded to cents."""
from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def q(x: Decimal) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def emi(principal, annual_rate, months: int) -> Decimal:
    principal, rate = Decimal(principal), Decimal(annual_rate)
    if rate == 0:
        return q(principal / months)
    r = rate / Decimal(1200)
    f = (1 + r) ** months
    return q(principal * r * f / (f - 1))


def add_months(d: date, n: int) -> date:
    y = d.year + (d.month - 1 + n) // 12
    m = (d.month - 1 + n) % 12 + 1
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def build_schedule(principal, annual_rate, months: int, start: date):
    """Returns (regular_emi, rows). The last row clears the exact remaining balance."""
    principal = Decimal(principal)
    pay = emi(principal, annual_rate, months)
    r = Decimal(annual_rate) / Decimal(1200)
    balance, rows = principal, []
    for i in range(1, months + 1):
        interest = q(balance * r)
        opening = balance
        if i == months:
            amount = balance + interest
        else:
            amount = pay
            balance -= (pay - interest)
        rows.append({"installment_no": i, "due_date": add_months(start, i), "amount_due": q(amount),
                     "principal": q(amount - interest), "interest": interest,
                     "balance": q(opening + interest - amount)})
    return pay, rows


PAYOFF_PERCENT = 3


def breakdown(loan, rows, today):
    """Allocate each installment using the original reducing-balance schedule."""
    zero = Decimal("0.00")
    _, plan = build_schedule(loan.principal, loan.annual_rate, loan.tenure_months,
                             loan.disbursed_at.date() if loan.disbursed_at else today)
    scheduled_interest = sum(r["interest"] for r in plan)
    paid_principal = paid_interest = fees = waived = zero
    parts = []
    paid_count = 0
    consistent = len(rows) == len(plan)
    for row, item in zip(rows, plan):
        settled = row.status == "SETTLED"
        principal = item["principal"]
        interest = zero if settled else item["interest"]
        fee = row.amount_paid - principal if settled else zero
        if settled:
            waived += item["interest"]
            fees += fee
        if row.status in ("PAID", "LATE", "SETTLED"):
            paid_principal += principal
            paid_interest += interest
            paid_count += 1
        consistent &= (row.installment_no == item["installment_no"]
                       and row.amount_due == principal + interest + fee
                       and row.amount_paid == (zero if row.status == "PENDING" else row.amount_due))
        parts.append(dict(principal=principal, interest=interest, fee=fee,
                          balance=item["balance"]))
    outstanding = loan.principal - paid_principal
    quote = None
    if (loan.status == "REPAYING" and consistent and 0 < paid_count < len(rows)
            and outstanding > 0 and rows[paid_count].due_date > today
            and all(r.status in ("PAID", "LATE") for r in rows[:paid_count])
            and all(r.status == "PENDING" for r in rows[paid_count:])):
        fee = q(outstanding * PAYOFF_PERCENT / 100)
        quote = dict(principal=outstanding, fee=fee, amount=outstanding + fee,
                     waived=scheduled_interest - paid_interest, paid_count=paid_count)
    return dict(scheduled_interest=scheduled_interest, principal_paid=paid_principal,
                interest_paid=paid_interest, outstanding=outstanding, fees=fees,
                waived=waived, percent=PAYOFF_PERCENT, quote=quote), parts
