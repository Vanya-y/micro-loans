"""ORM models mapped onto the tables created by schema.sql (no create_all here)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, Enum, ForeignKey,
                        Numeric, SmallInteger, String, Text, func)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

LIFECYCLE = ("APPLIED", "RISK_ASSESSED", "APPROVED", "REJECTED",
             "FUNDED", "REPAYING", "CLOSED", "DEFAULTED")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(Enum("borrower", "lender", "admin", "auditor", name="role"), default="borrower")
    authenticator: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    subject_ref: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    public_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kyc_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    kyc_signature: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kyc_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Wallet(Base):
    __tablename__ = "wallets"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    balance: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"))


class BorrowerProfile(Base):
    __tablename__ = "borrower_profiles"
    repayment_history: Mapped[str | None] = mapped_column(String(16), nullable=True)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    attestation: Mapped[str | None] = mapped_column(Text, nullable=True)
    monthly_income: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    monthly_debt: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    employment_years: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal("0"))
    bill_payment_rate: Mapped[Decimal] = mapped_column(Numeric(4, 3), default=Decimal("0"))
    topup_regularity: Mapped[Decimal] = mapped_column(Numeric(4, 3), default=Decimal("0"))
    savings_ratio: Mapped[Decimal] = mapped_column(Numeric(4, 3), default=Decimal("0"))


class LoanApplication(Base):
    __tablename__ = "loan_applications"
    repayment_history: Mapped[str | None] = mapped_column(String(16), nullable=True)
    product_terms: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    tenure_months: Mapped[int] = mapped_column(SmallInteger)
    purpose: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(Enum(*LIFECYCLE, name="app_status"), default="APPLIED")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("loan_applications.id", ondelete="CASCADE"))
    risk_score: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    risk_band: Mapped[str] = mapped_column(Enum("LOW", "MEDIUM", "HIGH", name="band"))
    recommendation: Mapped[str] = mapped_column(Enum("APPROVE", "REVIEW", "REJECT", name="reco"))
    inputs: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    explanation_json: Mapped[list] = mapped_column(JSON)
    model_version: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Loan(Base):
    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("loan_applications.id"), unique=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    lender_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    principal: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tenure_months: Mapped[int] = mapped_column(SmallInteger)
    emi_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    status: Mapped[str] = mapped_column(Enum("APPROVED", "REJECTED", "FUNDED", "REPAYING", "CLOSED", "DEFAULTED",
                                             name="loan_status"))
    agreement: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    disbursed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Repayment(Base):
    __tablename__ = "repayments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    loan_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("loans.id", ondelete="CASCADE"))
    installment_no: Mapped[int] = mapped_column(SmallInteger)
    due_date: Mapped[date] = mapped_column(Date)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"))
    status: Mapped[str] = mapped_column(Enum("PENDING", "PAID", "LATE", "MISSED", "SETTLED", name="repay_status"),
                                        default="PENDING")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    from_user: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    to_user: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    type: Mapped[str] = mapped_column(Enum("DEPOSIT", "DISBURSEMENT", "REPAYMENT", name="tx_type"))
    loan_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("loans.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LedgerEntry(Base):
    __tablename__ = "ledger"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(50))
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int] = mapped_column(BigInteger)
    payload: Mapped[str] = mapped_column(Text)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    ts: Mapped[Decimal] = mapped_column(Numeric(20, 6))

class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id"))
    file_name: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(500))
    sha256_hash: Mapped[str] = mapped_column(String(64))
    ipfs_cid: Mapped[str] = mapped_column(String(100))


class LoanProduct(Base):
    __tablename__ = "loan_products"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    min_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    max_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    min_months: Mapped[int] = mapped_column(SmallInteger)
    max_months: Mapped[int] = mapped_column(SmallInteger)
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(BigInteger, default=1)
