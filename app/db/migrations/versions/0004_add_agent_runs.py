"""Add agent runs, their trace steps, and recommendations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

DECISIONS = "'approve', 'reject', 'refer_to_human'"


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_as", sa.String(15), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status IN ('in_progress', 'ended')", name=op.f("ck_agent_runs_status_values")
        ),
        sa.CheckConstraint(
            "ended_as IS NULL OR ended_as IN ('submitted', 'failed', 'limit_reached')",
            name=op.f("ck_agent_runs_ended_as_values"),
        ),
        sa.CheckConstraint(
            "(status = 'ended') = (ended_at IS NOT NULL) AND (status = 'ended') = (ended_as IS NOT NULL)",
            name=op.f("ck_agent_runs_ended_is_complete"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_agent_runs_application_id_applications"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_runs")),
        sa.UniqueConstraint("application_id", name=op.f("uq_agent_runs_application_id")),
    )

    op.create_table(
        "trace_steps",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("result", sa.String(40), nullable=False),
        sa.Column("input", postgresql.JSONB(), nullable=False),
        sa.Column("output", postgresql.JSONB(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.CheckConstraint("sequence >= 1", name=op.f("ck_trace_steps_sequence_positive")),
        sa.CheckConstraint("attempt IN (1, 2)", name=op.f("ck_trace_steps_attempt_values")),
        sa.CheckConstraint(
            "kind IN ('ai_call', 'tool_call')", name=op.f("ck_trace_steps_kind_values")
        ),
        sa.CheckConstraint("duration_ms >= 0", name=op.f("ck_trace_steps_duration_non_negative")),
        sa.CheckConstraint(
            "(kind = 'ai_call') = (input_tokens IS NOT NULL) AND (kind = 'ai_call') = (cached_input_tokens IS NOT NULL) AND (kind = 'ai_call') = (output_tokens IS NOT NULL)",
            name=op.f("ck_trace_steps_only_ai_calls_have_tokens"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["agent_runs.id"], name=op.f("fk_trace_steps_run_id_agent_runs")
        ),
        sa.PrimaryKeyConstraint("run_id", "sequence", name=op.f("pk_trace_steps")),
    )

    op.create_table(
        "recommendations",
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("original_decision", sa.String(20), nullable=True),
        sa.Column("reasons", postgresql.JSONB(), nullable=False),
        sa.Column("replacement_reason", sa.Text(), nullable=True),
        sa.Column("failure_code", sa.String(30), nullable=True),
        sa.Column("final_check_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"decision IN ({DECISIONS})", name=op.f("ck_recommendations_decision_values")
        ),
        sa.CheckConstraint(
            f"original_decision IS NULL OR original_decision IN ({DECISIONS})",
            name=op.f("ck_recommendations_original_decision_values"),
        ),
        sa.CheckConstraint(
            "source IN ('ai', 'replaced_by_system', 'system_fallback')",
            name=op.f("ck_recommendations_source_values"),
        ),
        sa.CheckConstraint(
            "source <> 'ai' OR (run_id IS NOT NULL AND final_check_id IS NOT NULL AND original_decision IS NOT NULL AND original_decision = decision AND replacement_reason IS NULL AND failure_code IS NULL)",
            name=op.f("ck_recommendations_ai_is_kept_after_a_final_check"),
        ),
        sa.CheckConstraint(
            "source <> 'replaced_by_system' OR (decision = 'refer_to_human' AND run_id IS NOT NULL AND final_check_id IS NOT NULL AND original_decision IS NOT NULL AND replacement_reason IS NOT NULL AND failure_code IS NULL)",
            name=op.f("ck_recommendations_replaced_is_a_referral"),
        ),
        sa.CheckConstraint(
            "source <> 'system_fallback' OR (decision = 'refer_to_human' AND original_decision IS NULL AND replacement_reason IS NULL AND failure_code IS NOT NULL)",
            name=op.f("ck_recommendations_fallback_is_a_referral"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_recommendations_application_id_applications"),
        ),
        sa.ForeignKeyConstraint(
            ["final_check_id"],
            ["evaluations.id"],
            name=op.f("fk_recommendations_final_check_id_evaluations"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["agent_runs.id"], name=op.f("fk_recommendations_run_id_agent_runs")
        ),
        sa.PrimaryKeyConstraint("application_id", name=op.f("pk_recommendations")),
        sa.UniqueConstraint("run_id", name=op.f("uq_recommendations_run_id")),
    )


def downgrade() -> None:
    op.drop_table("recommendations")
    op.drop_table("trace_steps")
    op.drop_table("agent_runs")
