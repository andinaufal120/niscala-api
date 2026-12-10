"""create installment requests and add review permission to assignments

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-10 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "manager_assignments",
        sa.Column(
            "can_decide_installment_requests",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )
    op.create_table(
        "installment_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rent_bill_id", sa.Uuid(), sa.ForeignKey("rent_bills.id"), nullable=False
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("revisions", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name="version"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'declined', 'withdrawn', 'closed')",
            name="status",
        ),
    )
    op.create_index(
        "ix_installment_requests_rent_bill_id", "installment_requests", ["rent_bill_id"]
    )


def downgrade() -> None:
    op.drop_table("installment_requests")
    op.drop_column("manager_assignments", "can_decide_installment_requests")
