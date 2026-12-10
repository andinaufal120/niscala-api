"""Create the installment payment ledger.

Revision ID: 0026
Revises: 0025
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "installment_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rent_bill_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("received_on", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("storage_key", sa.String(), nullable=True),
        sa.Column("content_type", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "amount > 0", name=op.f("ck_installment_payments_amount_positive")
        ),
        sa.CheckConstraint(
            "method IN ('transfer', 'cash')",
            name=op.f("ck_installment_payments_method"),
        ),
        sa.CheckConstraint(
            "status IN ('awaitingVerification', 'recorded', 'rejected', 'voided')",
            name=op.f("ck_installment_payments_status"),
        ),
        sa.ForeignKeyConstraint(
            ["rent_bill_id"],
            ["rent_bills.id"],
            name=op.f("fk_installment_payments_rent_bill_id_rent_bills"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_installment_payments")),
        sa.UniqueConstraint(
            "storage_key", name=op.f("uq_installment_payments_storage_key")
        ),
    )
    op.create_index(
        op.f("ix_installment_payments_rent_bill_id"),
        "installment_payments",
        ["rent_bill_id"],
    )


def downgrade() -> None:
    op.drop_table("installment_payments")
