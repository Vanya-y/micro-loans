from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.finance import add_months, build_schedule, emi
from app.risk_service import assess
from app.state_machine import InvalidTransition, assert_transition, can_transition


def test_emi_known_value():
    assert emi(10000, 12, 12) == Decimal("888.49")


def test_emi_zero_rate():
    assert emi(1200, 0, 12) == Decimal("100.00")


def test_schedule_pays_off_exactly():
    pay, rows = build_schedule(10000, 12, 12, date(2027, 1, 18))
    assert len(rows) == 12 and [r["installment_no"] for r in rows] == list(range(1, 13))
    assert pay == Decimal("888.49")
    total = sum(r["amount_due"] for r in rows)
    assert Decimal("10600") < total < Decimal("10700")          # principal + ~661.9 interest
    assert abs(rows[-1]["amount_due"] - pay) < Decimal("1.00")  # last row only absorbs rounding
    assert all(rows[i]["due_date"] < rows[i + 1]["due_date"] for i in range(11))


def test_schedule_zero_rate_total_equals_principal():
    _, rows = build_schedule(1200, 0, 12, date(2027, 1, 1))
    assert sum(r["amount_due"] for r in rows) == Decimal("1200.00")


def test_add_months_clamps_day():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2027, 12, 15), 2) == date(2028, 2, 15)
    assert add_months(date(2027, 1, 31), 13) == date(2028, 2, 29)   # leap year


def test_state_machine_happy_path():
    path = ["APPLIED", "RISK_ASSESSED", "APPROVED", "FUNDED", "REPAYING", "CLOSED"]
    for a, b in zip(path, path[1:]):
        assert can_transition(a, b)


def test_state_machine_blocks_illegal_moves():
    for a, b in [("APPROVED", "REPAYING"), ("REJECTED", "FUNDED"), ("FUNDED", "FUNDED"),
                 ("CLOSED", "REPAYING"), ("APPLIED", "APPROVED"), ("RISK_ASSESSED", "FUNDED")]:
        try:
            assert_transition(a, b)
        except InvalidTransition:
            continue
        raise AssertionError(f"{a}->{b} should be illegal")


def _profile(**kw):
    base = dict(monthly_income=30000, monthly_debt=4000, employment_years=2.5,
                bill_payment_rate=0.92, topup_regularity=0.85, savings_ratio=0.12)
    base.update(kw)
    return SimpleNamespace(**base)


def test_good_borrower_is_low_risk():
    r = assess(_profile(), Decimal("10000"), 12)
    assert r["risk_band"] == "LOW" and r["recommendation"] == "APPROVE"


def test_risky_borrower_is_high_risk():
    p = _profile(monthly_income=15000, monthly_debt=9000, employment_years=0.5,
                 bill_payment_rate=0.5, topup_regularity=0.3, savings_ratio=0)
    r = assess(p, Decimal("60000"), 12)
    assert r["risk_band"] == "HIGH" and r["recommendation"] == "REJECT"


def test_explanation_shape_and_hash():
    r = assess(_profile(), Decimal("10000"), 12)
    assert len(r["explanation"]) == 4 and len(r["explanation_hash"]) == 64
    assert all(set(e) == {"feature", "value", "impact", "direction", "text"} for e in r["explanation"])
    assert r == {**r, **assess(_profile(), Decimal("10000"), 12)}   # deterministic


def test_medium_review_and_shap_ranking():
    from app.risk_service import predict

    p = _profile(monthly_income=10000, monthly_debt=4000, employment_years=5,
                 bill_payment_rate=.7, savings_ratio=.175, topup_regularity=.6)
    result = assess(p, Decimal("36000"), 12)
    score, impacts = predict([.4, result["financials"]["emi"]/10000, .7, 5, .175, .6, 0,36000,12,12,result["financials"]["emi"],result["financials"]["foir"]])
    assert result["risk_score"] == Decimal(f"{score:.4f}")
    assert result["risk_band"] == "MEDIUM"
    assert result["recommendation"] == "REVIEW"
    assert [e["impact"] for e in result["explanation"]] == [
        f"{v:+.3f}" for v in sorted(impacts, key=abs, reverse=True)[:4]]


def test_history_feature_order():
    def score(history):
        return assess(_profile(repayment_history=history), Decimal("10000"), 12)["risk_score"]

    assert score("on_time") < score("none") < score("late") < score("missed")
    assert score(None) == score("none")
