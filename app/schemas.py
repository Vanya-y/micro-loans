from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    email_code: str = Field(pattern=r"^[0-9]{8}$")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=150)
    password: str = Field(min_length=12, max_length=64)
    role: Literal["borrower", "lender"] = "borrower"   # admins are created manually


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    kyc_verified: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    entity_type: str
    entity_id: int
    payload: str
    prev_hash: str
    hash: str
    ts: Decimal


class VerifyOut(BaseModel):
    original_hash: str | None = None
    modified_hash: str | None = None
    valid: bool
    entries_checked: int
    first_invalid_id: int | None
    reason: str | None


# ---- profile ----
class ProfileIn(BaseModel):
    attestation: str | None = Field(default=None, pattern="^[a-f0-9]{128}$")
    repayment_history: Literal["none", "on_time", "late", "missed"] | None = None
    monthly_income: Decimal = Field(gt=0, le=10_000_000, decimal_places=2)
    monthly_debt: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    employment_years: Decimal = Field(ge=0, le=60, decimal_places=1)
    bill_payment_rate: Decimal = Field(ge=0, le=1, decimal_places=3)
    topup_regularity: Decimal = Field(ge=0, le=1, decimal_places=3)
    savings_ratio: Decimal = Field(ge=0, le=1, decimal_places=3)


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)


# ---- wallet ----
class DepositIn(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    from_user: int | None
    to_user: int | None
    amount: Decimal
    type: str
    loan_id: int | None
    created_at: datetime | None


class WalletOut(BaseModel):
    balance: Decimal
    transactions: list[TransactionOut]


# ---- applications ----
class ApplyIn(BaseModel):
    product_id: int | None = Field(None, gt=0)
    product_version: int | None = Field(None, gt=0)
    amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    tenure_months: int = Field(ge=1, le=60)
    purpose: str | None = Field(None, max_length=255)


class RiskOut(BaseModel):
    financials: dict | None = None
    risk_score: Decimal
    risk_band: str
    recommendation: str
    explanation: list[dict[str, str]]
    model_version: str


class ApplicationOut(BaseModel):
    repayment_history: str | None = None
    product_terms: dict | None = None
    loan_id: int | None = None
    id: int
    borrower_id: int
    amount: Decimal
    tenure_months: int
    purpose: str | None
    status: str
    created_at: datetime | None
    risk: RiskOut | None


class DecisionIn(BaseModel):
    approve: bool
    annual_rate: Decimal | None = Field(None, gt=0, le=60, decimal_places=2)
    note: str | None = Field(None, max_length=255)


# ---- loans ----
class LoanOut(BaseModel):
    agreement: dict | None = None
    model_config = ConfigDict(from_attributes=True)
    id: int
    application_id: int
    borrower_id: int
    lender_id: int
    principal: Decimal
    annual_rate: Decimal
    tenure_months: int
    emi_amount: Decimal
    status: str
    decision_note: str | None
    decided_at: datetime | None
    disbursed_at: datetime | None


class PayoffRequest(BaseModel):
    amount: Decimal = Field(gt=0, decimal_places=2)
    paid_count: int = Field(ge=1, le=59)


class RepaymentOut(BaseModel):
    principal: Decimal
    interest: Decimal
    fee: Decimal
    balance: Decimal
    model_config = ConfigDict(from_attributes=True)
    installment_no: int
    due_date: date
    amount_due: Decimal
    amount_paid: Decimal
    status: str
    paid_at: datetime | None


class LoanDetailOut(LoanOut):
    breakdown: dict
    schedule: list[RepaymentOut]
    total_repayable: Decimal
    amount_remaining: Decimal
