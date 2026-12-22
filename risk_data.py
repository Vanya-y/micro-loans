"""Deterministic synthetic amortizing loans. No observed default data."""

import numpy as np
from app.finance import emi


def synthetic(seed=42, size=25000):
    rng = np.random.default_rng(seed)
    debt, bills, years, savings, topup = (
        rng.uniform(size=(5, size)) * np.array([0.70, 0.6, 10, 0.35, 0.8])[:, None]
        + np.array([0, 0.4, 0, 0, 0.2])[:, None]
    )
    history = rng.choice([-1, 0, 1, 2], size=size, p=[0.45, 0.30, 0.18, 0.07])
    income = rng.integers(10000, 150001, size)
    months = rng.integers(1, 61, size)
    rates = rng.choice([5, 8, 10.5, 12, 15, 20, 25, 36, 48, 60], size)
    principal = np.clip(
        np.round(income * months * rng.uniform(0.01, 0.55, size)), 1000, 1000000
    )
    payment = np.array(
        [
            float(emi(int(a), str(r), int(n)))
            for a, r, n in zip(principal, rates, months)
        ]
    )
    burden = payment / income
    foir = burden + debt
    x = np.column_stack(
        [
            debt,
            burden,
            bills,
            years,
            savings,
            topup,
            history,
            principal,
            months,
            rates,
            payment,
            foir,
        ]
    )
    z = (
        -1.9
        + 2 * (debt - 0.35)
        + 3 * (burden - 0.25)
        + 3 * (foir - 0.6)
        - 4 * (bills - 0.7)
        - 0.2 * (years - 5)
        - 4 * (savings - 0.175)
        - 1.5 * (topup - 0.6)
        + 0.65 * history
        + 0.008 * (rates - 12)
    )
    return x, rng.random(size) < 1 / (1 + np.exp(-z))
