"""Add officer decisions, disbursements, and the status history."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

STATUS_VALUES = "'submitted', 'in_review', 'pending_approval', 'approved', 'rejected', 'disbursed'"


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_applications_status_values"), "applications", f"status IN ({STATUS_VALUES})"
    )

    op.add_column("evaluations", sa.Column("identity_result", sa.String(20), nullable=True))
    op.create_check_constraint(
        op.f("ck_evaluations_identity_result_values"),
        "evaluations",
        "identity_result IS NULL OR identity_result IN ('match', 'mismatch', 'not_confirmed')",
    )
    op.create_index(
        "uq_evaluations_final_check",
        "evaluations",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("identity_result IS NOT NULL"),
    )

    op.create_table(
        "status_changes",
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("from_status", sa.String(30), nullable=True),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(10), nullable=False),
        sa.Column("officer_id", sa.String(50), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.CheckConstraint("sequence >= 1", name=op.f("ck_status_changes_sequence_positive")),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({STATUS_VALUES})",
            name=op.f("ck_status_changes_from_status_values"),
        ),
        sa.CheckConstraint(
            "(from_status IS NULL) = (sequence = 1)",
            name=op.f("ck_status_changes_only_first_has_no_from"),
        ),
        sa.CheckConstraint(
            f"to_status IN ({STATUS_VALUES})", name=op.f("ck_status_changes_to_status_values")
        ),
        sa.CheckConstraint(
            "actor IN ('system', 'agent', 'officer')", name=op.f("ck_status_changes_actor_values")
        ),
        sa.CheckConstraint(
            "(actor = 'officer') = (officer_id IS NOT NULL)",
            name=op.f("ck_status_changes_officer_named"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_status_changes_application_id_applications"),
        ),
        sa.PrimaryKeyConstraint("application_id", "sequence", name=op.f("pk_status_changes")),
    )
    # Applications stored before this migration get the entry that new ones get at submission.
    op.execute(
        "INSERT INTO status_changes (application_id, sequence, to_status, changed_at, actor) "
        "SELECT id, 1, 'submitted', submitted_at, 'system' FROM applications"
    )

    op.create_table(
        "decisions",
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("officer_id", sa.String(50), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("policy_exception", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')", name=op.f("ck_decisions_decision_values")
        ),
        sa.CheckConstraint(
            "NOT policy_exception OR (decision = 'approved' AND note IS NOT NULL)",
            name=op.f("ck_decisions_exception_is_an_approval_with_note"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_decisions_application_id_applications"),
        ),
        sa.PrimaryKeyConstraint("application_id", name=op.f("pk_decisions")),
        sa.UniqueConstraint(
            "application_id", "decision", "officer_id", name=op.f("uq_decisions_application_id")
        ),
    )

    op.create_table(
        "disbursements",
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("approved_by", sa.String(50), nullable=False),
        sa.Column("officer_id", sa.String(50), nullable=False),
        sa.Column("amount", sa.Numeric(15, 0), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("reference", sa.String(40), nullable=False),
        sa.Column("disbursed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision = 'approved'", name=op.f("ck_disbursements_only_approved")),
        sa.CheckConstraint(
            "officer_id <> approved_by", name=op.f("ck_disbursements_different_officer")
        ),
        sa.CheckConstraint("amount >= 1", name=op.f("ck_disbursements_amount_positive")),
        sa.CheckConstraint(
            "char_length(idempotency_key) >= 1",
            name=op.f("ck_disbursements_idempotency_key_not_empty"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id", "decision", "approved_by"],
            ["decisions.application_id", "decisions.decision", "decisions.officer_id"],
            name=op.f("fk_disbursements_application_id_decisions"),
        ),
        sa.PrimaryKeyConstraint("application_id", name=op.f("pk_disbursements")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_disbursements_idempotency_key")),
        sa.UniqueConstraint("reference", name=op.f("uq_disbursements_reference")),
    )


def downgrade() -> None:
    op.drop_table("disbursements")
    op.drop_table("decisions")
    op.drop_table("status_changes")
    op.drop_index("uq_evaluations_final_check", table_name="evaluations")
    op.drop_column("evaluations", "identity_result")
    op.drop_constraint(op.f("ck_applications_status_values"), "applications", type_="check")
