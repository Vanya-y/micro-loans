"""Synthetic demo model. Each boosted stump contributes to one feature."""

import hashlib
import json
import math
from decimal import Decimal
from pathlib import Path

_data = Path(__file__).with_name("risk_model.json").read_bytes()
MODEL_VERSION = "gb-v3-" + hashlib.sha256(_data).hexdigest()[:12]
MODEL = json.loads(_data)
LOW, HIGH = MODEL.get("cutoffs", [0.2, 0.5])
FEATURES = [
    ("debt_ratio", "Existing debt vs income"),
    ("emi_burden", "Monthly EMI vs income"),
    ("bill_payment_rate", "Utility bills paid on time"),
    ("employment_years", "Employment stability"),
    ("savings_ratio", "Savings habit"),
    ("topup_regularity", "Regular mobile top-ups"),
    ("repayment_history", "Previous loan repayments"),
    ("principal", "Principal (INR)"),
    ("months", "Tenure (months)"),
    ("rate", "Annual interest (%)"),
    ("emi", "Monthly EMI (INR)"),
    ("foir", "Total obligations vs income"),
]


HISTORY = {"on_time": -1, "none": 0, "late": 1, "missed": 2}


def predict(values):
    impacts = [0.0] * len(FEATURES)
    for i, cutoff, left, right in MODEL["stumps"]:
        impacts[i] += left if values[i] <= cutoff else right
    return 1 / (1 + math.exp(-MODEL["base"] - sum(impacts))), impacts


def assess(profile, amount, tenure_months: int, annual_rate=12) -> dict:
    from .finance import emi

    payment = float(emi(amount, annual_rate, tenure_months))
    income = float(profile.monthly_income)
    values = [
        float(profile.monthly_debt) / income,
        payment / income,
        float(profile.bill_payment_rate),
        float(profile.employment_years),
        float(profile.savings_ratio),
        float(profile.topup_regularity),
        HISTORY[getattr(profile, "repayment_history", None) or "none"],
        float(amount),
        float(tenure_months),
        float(annual_rate),
        payment,
        (float(profile.monthly_debt) + payment) / income,
    ]
    p, impacts = predict(values)
    contributions = [
        (
            key,
            label,
            impact,
            f"{v:g} years"
            if key == "employment_years"
            else f"{v:g}"
            if key in ("principal", "months", "rate", "emi")
            else f"{v:.0%}",
        )
        for (key, label), impact, v in zip(FEATURES, impacts, values)
    ]
    description = {-1: "on time", 0: "no reported history", 1: "late", 2: "missed"}
    contributions[6] = (*contributions[6][:3], description[values[6]])
    band = "LOW" if p < LOW else "MEDIUM" if p < HIGH else "HIGH"
    reco = {"LOW": "APPROVE", "MEDIUM": "REVIEW", "HIGH": "REJECT"}[band]

    outside = [
        FEATURES[i][0]
        for i, (low, high) in enumerate(
            [
                (0, 0.7),
                (0, 0.5),
                (0.4, 1),
                (0, 10),
                (0, 0.35),
                (0.2, 1),
                (-1, 2),
                (1000, 1000000),
                (1, 60),
                (5, 60),
                (0, 1050000),
                (0, 2.5),
            ]
        )
        if not low <= values[i] <= high
    ]
    blocked = values[0] + values[1] >= 1 or values[0] > 0.7 or values[1] > 0.5
    if blocked:
        band, reco = "HIGH", "REJECT"
    elif outside and band == "LOW":
        band, reco = "MEDIUM", "REVIEW"
    top = sorted(contributions, key=lambda t: abs(t[2]), reverse=True)[:4]
    explanation = [
        {
            "feature": k,
            "value": fv,
            "impact": f"{c:+.3f}",
            "direction": "increases risk" if c > 0 else "reduces risk",
            "text": f"{label} ({fv}) {'increased' if c > 0 else 'reduced'} the risk",
        }
        for k, label, c, fv in top
    ]

    explanation_hash = hashlib.sha256(
        json.dumps(explanation, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "financials": dict(
            emi=payment,
            foir=values[-1],
            remaining=round(income - float(profile.monthly_debt) - payment, 2),
            rate=float(annual_rate),
        ),
        "outside": outside,
        "blocked": blocked,
        "risk_score": Decimal(f"{p:.4f}"),
        "risk_band": band,
        "recommendation": reco,
        "explanation": explanation,
        "model_version": MODEL_VERSION,
        "explanation_hash": explanation_hash,
    }
