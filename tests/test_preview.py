from types import SimpleNamespace
from unittest.mock import Mock

from app.routers.applications import preview
from app.schemas import ApplyIn, ProfileIn, RiskOut


def test_draft_preview_does_not_write():
    db = Mock()
    db.execute.return_value.all.return_value = []
    profile = ProfileIn(
        monthly_income=30000,
        monthly_debt=4000,
        employment_years=2.5,
        savings_ratio=0.12,
        bill_payment_rate=0.92,
        topup_regularity=0.85,
        repayment_history="none",
    )
    draft = ApplyIn(amount=12000, tenure_months=6)
    output = preview(profile, draft, SimpleNamespace(id=1), db)
    risk = RiskOut.model_validate(output)
    assert 0 <= risk.risk_score <= 1
    assert risk.financials["estimated"]
    assert risk.model_version and risk.explanation
    db.add.assert_not_called()
    db.flush.assert_not_called()
    db.commit.assert_not_called()
