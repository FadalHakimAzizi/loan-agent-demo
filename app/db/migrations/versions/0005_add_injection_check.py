"""Add the result of the injection check.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

KINDS = "ck_trace_steps_kind_values"
TOKENS = "ck_trace_steps_only_ai_calls_have_tokens"


def _tokens(has_tokens: str) -> str:
    columns = ("input_tokens", "cached_input_tokens", "output_tokens")
    return " AND ".join(f"({has_tokens}) = ({column} IS NOT NULL)" for column in columns)


def upgrade() -> None:
    op.add_column("applications", sa.Column("injection_check", sa.String(20), nullable=True))
    op.add_column(
        "applications",
        sa.Column("injection_checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Applications that were reviewed before this check existed.
    op.execute(
        """
        UPDATE applications
        SET injection_check = 'not_checked', injection_checked_at = recommendations.created_at
        FROM recommendations
        WHERE recommendations.application_id = applications.id
        """
    )
    op.create_check_constraint(
        op.f("ck_applications_injection_check_values"),
        "applications",
        "injection_check IS NULL OR injection_check IN ('possible_injection', 'no_sign', 'not_checked')",
    )
    op.create_check_constraint(
        op.f("ck_applications_injection_check_has_time"),
        "applications",
        "(injection_check IS NULL) = (injection_checked_at IS NULL)",
    )
    op.drop_constraint(op.f(KINDS), "trace_steps")
    op.create_check_constraint(
        op.f(KINDS), "trace_steps", "kind IN ('ai_call', 'tool_call', 'injection_check')"
    )
    op.drop_constraint(op.f(TOKENS), "trace_steps")
    op.create_check_constraint(op.f(TOKENS), "trace_steps", _tokens("kind <> 'tool_call'"))


def downgrade() -> None:
    op.execute("DELETE FROM trace_steps WHERE kind = 'injection_check'")
    op.drop_constraint(op.f(TOKENS), "trace_steps")
    op.create_check_constraint(op.f(TOKENS), "trace_steps", _tokens("kind = 'ai_call'"))
    op.drop_constraint(op.f(KINDS), "trace_steps")
    op.create_check_constraint(op.f(KINDS), "trace_steps", "kind IN ('ai_call', 'tool_call')")
    op.drop_constraint(op.f("ck_applications_injection_check_has_time"), "applications")
    op.drop_constraint(op.f("ck_applications_injection_check_values"), "applications")
    op.drop_column("applications", "injection_checked_at")
    op.drop_column("applications", "injection_check")
