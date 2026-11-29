"""ORM models for applications, evaluations, and rule results.

Columns and constraints follow specs/001-loan-intake-policy/data-model.md. Check constraints are a
second line of defence behind the request validation, so bad data cannot be stored even by code
that skips the API.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

MAX_MONEY = 999_999_999_999_999  # the largest value NUMERIC(15,0) can hold
MAX_TENOR_MONTHS = 600


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint("nik ~ '^00[0-9]{14}$'", name="nik_format"),
        CheckConstraint("char_length(full_name) >= 1", name="full_name_not_empty"),
        CheckConstraint("char_length(purpose) >= 1", name="purpose_not_empty"),
        CheckConstraint(
            f"monthly_income >= 0 AND monthly_income <= {MAX_MONEY}", name="monthly_income_range"
        ),
        CheckConstraint(
            f"requested_amount >= 1 AND requested_amount <= {MAX_MONEY}",
            name="requested_amount_range",
        ),
        CheckConstraint(
            f"tenor_months >= 1 AND tenor_months <= {MAX_TENOR_MONTHS}", name="tenor_months_range"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(100))
    nik: Mapped[str] = mapped_column(CHAR(16))
    birth_date: Mapped[date] = mapped_column(Date)
    monthly_income: Mapped[Decimal] = mapped_column(Numeric(15, 0))
    requested_amount: Mapped[Decimal] = mapped_column(Numeric(15, 0))
    tenor_months: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(500))
    # "submitted" in feature 001; features 003 and 004 add the other statuses and their checks.
    status: Mapped[str] = mapped_column(String(30))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    application_date: Mapped[date] = mapped_column(Date)

    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="application", order_by="Evaluation.sequence"
    )


class Evaluation(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("application_id", "sequence"),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint("outcome IN ('passed', 'failed', 'incomplete')", name="outcome_values"),
        CheckConstraint(
            "credit_score IS NULL OR credit_score BETWEEN 300 AND 850", name="credit_score_range"
        ),
        CheckConstraint(
            "current_days_overdue IS NULL OR current_days_overdue >= 0",
            name="current_days_overdue_non_negative",
        ),
        CheckConstraint(
            "existing_monthly_installments IS NULL OR existing_monthly_installments >= 0",
            name="existing_monthly_installments_non_negative",
        ),
        CheckConstraint(
            "credit_source IS NULL OR credit_source IN ('test', 'bureau')",
            name="credit_source_values",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_version: Mapped[str] = mapped_column(String(40))
    monthly_interest_rate: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    installment: Mapped[Decimal] = mapped_column(Numeric(15, 0))
    debt_service_ratio: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    credit_score: Mapped[int | None] = mapped_column(Integer)
    current_days_overdue: Mapped[int | None] = mapped_column(Integer)
    existing_monthly_installments: Mapped[Decimal | None] = mapped_column(Numeric(15, 0))
    credit_source: Mapped[str | None] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(12))

    application: Mapped[Application] = relationship(back_populates="evaluations")
    rule_results: Mapped[list["RuleResult"]] = relationship(
        back_populates="evaluation", order_by="RuleResult.rule_code"
    )


class RuleResult(Base):
    __tablename__ = "rule_results"
    __table_args__ = (
        CheckConstraint(
            "rule_code IN ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7')", name="rule_code_values"
        ),
        CheckConstraint("result IN ('pass', 'fail', 'not_evaluated')", name="result_values"),
    )

    evaluation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluations.id"), primary_key=True)
    rule_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    result: Mapped[str] = mapped_column(String(14))
    compared: Mapped[dict[str, Any]] = mapped_column(JSONB)
    threshold: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)

    evaluation: Mapped[Evaluation] = relationship(back_populates="rule_results")
