"""ORM models for applications and everything recorded about them.

Columns and constraints follow data-model.md of features 001, 003, 004, 005, and 007. Check
constraints are a second line of defence behind the request validation, so bad data cannot be stored
even by code that skips the API.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.domain.limits import MAX_MONEY, MAX_TENOR_MONTHS
from app.domain.recommendation import FailureCode, InjectionFlag, Recommended, Source
from app.domain.status import Actor, Status

_STATUS_VALUES = "'submitted', 'in_review', 'pending_approval', 'approved', 'rejected', 'disbursed'"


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
        CheckConstraint(f"status IN ({_STATUS_VALUES})", name="status_values"),
        CheckConstraint(
            "injection_check IS NULL"
            " OR injection_check IN ('possible_injection', 'no_sign', 'not_checked')",
            name="injection_check_values",
        ),
        CheckConstraint(
            "(injection_check IS NULL) = (injection_checked_at IS NULL)",
            name="injection_check_has_time",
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
    # Changed only by change_status() in app/applications.py, which follows the transition table.
    status: Mapped[Status] = mapped_column(String(30))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    application_date: Mapped[date] = mapped_column(Date)
    # Information for the officer (feature 005). Empty until the agent run has got this far.
    injection_check: Mapped[InjectionFlag | None] = mapped_column(String(20))
    injection_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="application", order_by="Evaluation.sequence"
    )
    status_changes: Mapped[list["StatusChange"]] = relationship(
        back_populates="application", order_by="StatusChange.sequence"
    )
    decision: Mapped["Decision | None"] = relationship(back_populates="application")
    agent_run: Mapped["AgentRun | None"] = relationship(back_populates="application")
    recommendation: Mapped["Recommendation | None"] = relationship(back_populates="application")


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
        CheckConstraint(
            "identity_result IS NULL OR identity_result IN ('match', 'mismatch', 'not_confirmed')",
            name="identity_result_values",
        ),
        # At most one final check per application.
        Index(
            "uq_evaluations_final_check",
            "application_id",
            unique=True,
            postgresql_where=text("identity_result IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_version: Mapped[str] = mapped_column(String(40))
    monthly_interest_rate: Mapped[Decimal] = mapped_column(Numeric())
    installment: Mapped[Decimal] = mapped_column(Numeric(16, 0))
    debt_service_ratio: Mapped[Decimal | None] = mapped_column(Numeric(44, 28))
    credit_score: Mapped[int | None] = mapped_column(Integer)
    current_days_overdue: Mapped[int | None] = mapped_column(Integer)
    existing_monthly_installments: Mapped[Decimal | None] = mapped_column(Numeric(15, 0))
    credit_source: Mapped[str | None] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(12))
    # Set only on the final check that the system makes after the agent run (feature 003).
    identity_result: Mapped[str | None] = mapped_column(String(20))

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


class StatusChange(Base):
    """One entry of the append-only status history."""

    __tablename__ = "status_changes"
    __table_args__ = (
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_STATUS_VALUES})", name="from_status_values"
        ),
        CheckConstraint("(from_status IS NULL) = (sequence = 1)", name="only_first_has_no_from"),
        CheckConstraint(f"to_status IN ({_STATUS_VALUES})", name="to_status_values"),
        CheckConstraint("actor IN ('system', 'agent', 'officer')", name="actor_values"),
        CheckConstraint("(actor = 'officer') = (officer_id IS NOT NULL)", name="officer_named"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    from_status: Mapped[Status | None] = mapped_column(String(30))
    to_status: Mapped[Status] = mapped_column(String(30))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor: Mapped[Actor] = mapped_column(String(10))
    officer_id: Mapped[str | None] = mapped_column(String(50))
    note: Mapped[str | None] = mapped_column(String(500))

    application: Mapped[Application] = relationship(back_populates="status_changes")


class Decision(Base):
    """An officer's approval or rejection. The primary key allows one per application."""

    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint("decision IN ('approved', 'rejected')", name="decision_values"),
        CheckConstraint(
            "NOT policy_exception OR (decision = 'approved' AND note IS NOT NULL)",
            name="exception_is_an_approval_with_note",
        ),
        # The target of the foreign key in disbursements.
        UniqueConstraint("application_id", "decision", "officer_id"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id"), primary_key=True
    )
    decision: Mapped[str] = mapped_column(String(10))
    officer_id: Mapped[str] = mapped_column(String(50))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(500))
    policy_exception: Mapped[bool] = mapped_column(Boolean)

    application: Mapped[Application] = relationship(back_populates="decision")
    disbursement: Mapped["Disbursement | None"] = relationship(back_populates="approval")


class Disbursement(Base):
    """The simulated payout of an approved application.

    The constraints below hold for every path into the database, not only for the API: the row needs
    an approval (foreign key and check), a second officer, and is the only one of its application.
    """

    __tablename__ = "disbursements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "decision", "approved_by"],
            ["decisions.application_id", "decisions.decision", "decisions.officer_id"],
        ),
        CheckConstraint("decision = 'approved'", name="only_approved"),
        CheckConstraint("officer_id <> approved_by", name="different_officer"),
        CheckConstraint("amount >= 1", name="amount_positive"),
        CheckConstraint("char_length(idempotency_key) >= 1", name="idempotency_key_not_empty"),
        UniqueConstraint("idempotency_key"),
        UniqueConstraint("reference"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    decision: Mapped[str] = mapped_column(String(10))
    approved_by: Mapped[str] = mapped_column(String(50))
    officer_id: Mapped[str] = mapped_column(String(50))
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 0))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    reference: Mapped[str] = mapped_column(String(40))
    disbursed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    approval: Mapped[Decision] = relationship(back_populates="disbursement")


class AgentRun(Base):
    """One review by the AI agent. The unique application makes a second run impossible."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint("application_id"),
        CheckConstraint("status IN ('in_progress', 'ended')", name="status_values"),
        CheckConstraint(
            "ended_as IS NULL OR ended_as IN ('submitted', 'failed', 'limit_reached')",
            name="ended_as_values",
        ),
        CheckConstraint(
            "(status = 'ended') = (ended_at IS NOT NULL)"
            " AND (status = 'ended') = (ended_as IS NOT NULL)",
            name="ended_is_complete",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id"))
    status: Mapped[str] = mapped_column(String(12))
    model: Mapped[str] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_as: Mapped[str | None] = mapped_column(String(15))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)

    application: Mapped[Application] = relationship(back_populates="agent_run")
    steps: Mapped[list["TraceStep"]] = relationship(
        back_populates="run", order_by="TraceStep.sequence"
    )


class TraceStep(Base):
    """One AI call or tool call of a run. Every text in it is masked before it gets here."""

    __tablename__ = "trace_steps"
    __table_args__ = (
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint("attempt IN (1, 2)", name="attempt_values"),
        CheckConstraint("kind IN ('ai_call', 'tool_call', 'injection_check')", name="kind_values"),
        CheckConstraint("duration_ms >= 0", name="duration_non_negative"),
        CheckConstraint(
            "(kind <> 'tool_call') = (input_tokens IS NOT NULL)"
            " AND (kind <> 'tool_call') = (cached_input_tokens IS NOT NULL)"
            " AND (kind <> 'tool_call') = (output_tokens IS NOT NULL)",
            name="only_ai_calls_have_tokens",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id"), primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    attempt: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    result: Mapped[str] = mapped_column(String(40))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reasoning: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)

    run: Mapped[AgentRun] = relationship(back_populates="steps")


class Recommendation(Base):
    """The outcome for the officer. Only a kept AI recommendation can be anything but a referral."""

    __tablename__ = "recommendations"
    __table_args__ = (
        UniqueConstraint("run_id"),
        CheckConstraint(
            "decision IN ('approve', 'reject', 'refer_to_human')", name="decision_values"
        ),
        CheckConstraint(
            "original_decision IS NULL"
            " OR original_decision IN ('approve', 'reject', 'refer_to_human')",
            name="original_decision_values",
        ),
        CheckConstraint(
            "source IN ('ai', 'replaced_by_system', 'system_fallback')", name="source_values"
        ),
        CheckConstraint(
            "source <> 'ai' OR (run_id IS NOT NULL AND final_check_id IS NOT NULL"
            " AND original_decision IS NOT NULL AND original_decision = decision"
            " AND replacement_reason IS NULL AND failure_code IS NULL)",
            name="ai_is_kept_after_a_final_check",
        ),
        CheckConstraint(
            "source <> 'replaced_by_system' OR (decision = 'refer_to_human'"
            " AND run_id IS NOT NULL AND final_check_id IS NOT NULL"
            " AND original_decision IS NOT NULL AND replacement_reason IS NOT NULL"
            " AND failure_code IS NULL)",
            name="replaced_is_a_referral",
        ),
        CheckConstraint(
            "source <> 'system_fallback' OR (decision = 'refer_to_human'"
            " AND original_decision IS NULL AND replacement_reason IS NULL"
            " AND failure_code IS NOT NULL)",
            name="fallback_is_a_referral",
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id"), primary_key=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"))
    decision: Mapped[Recommended] = mapped_column(String(20))
    source: Mapped[Source] = mapped_column(String(20))
    original_decision: Mapped[Recommended | None] = mapped_column(String(20))
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    replacement_reason: Mapped[str | None] = mapped_column(Text)
    failure_code: Mapped[FailureCode | None] = mapped_column(String(30))
    final_check_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluations.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="recommendation")
    final_check: Mapped[Evaluation | None] = relationship()


class DemoReset(Base):
    """A day on which the public demo was reset. The primary key makes a second reset impossible."""

    __tablename__ = "demo_resets"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    reset_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
