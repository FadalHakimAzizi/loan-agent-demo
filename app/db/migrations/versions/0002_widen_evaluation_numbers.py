"""Preserve evaluation numbers across the supported application input range."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "evaluations", "monthly_interest_rate", existing_type=sa.Numeric(7, 6), type_=sa.Numeric()
    )
    op.alter_column(
        "evaluations", "installment", existing_type=sa.Numeric(15, 0), type_=sa.Numeric(16, 0)
    )
    op.alter_column(
        "evaluations",
        "debt_service_ratio",
        existing_type=sa.Numeric(12, 8),
        type_=sa.Numeric(44, 28),
    )


def downgrade() -> None:
    op.alter_column(
        "evaluations",
        "debt_service_ratio",
        existing_type=sa.Numeric(44, 28),
        type_=sa.Numeric(12, 8),
    )
    op.alter_column(
        "evaluations", "installment", existing_type=sa.Numeric(16, 0), type_=sa.Numeric(15, 0)
    )
    op.alter_column(
        "evaluations", "monthly_interest_rate", existing_type=sa.Numeric(), type_=sa.Numeric(7, 6)
    )
