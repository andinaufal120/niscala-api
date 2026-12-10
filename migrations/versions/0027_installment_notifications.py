"""Add installment events and opt-in push delivery.

Revision ID: 0027
Revises: 0026
"""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

ORDINARY_TYPES = (
    "'billIssued', 'dueDateReminder', 'billOverdue', 'paymentStatusChanged', "
    "'complaintStatusChanged', 'complaintSubmitted', 'receiptUploaded', "
    "'cashPaymentRecorded', 'tenantActivated', 'managerActivated'"
)
INSTALLMENT_TYPES = (
    "'installmentRequestSubmitted', 'installmentRequestDecided', "
    "'installmentDueDateReminder', 'installmentOverdue', "
    "'installmentPaymentChanged', 'installmentReceiptUploaded', "
    "'installmentCashPaymentRecorded'"
)


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column(
            "supports_installments",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.drop_constraint(op.f("ck_notifications_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_type"),
        "notifications",
        f"type IN ({ORDINARY_TYPES}, {INSTALLMENT_TYPES})",
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM notifications WHERE type IN ({INSTALLMENT_TYPES})")
    op.drop_constraint(op.f("ck_notifications_type"), "notifications", type_="check")
    op.create_check_constraint(
        op.f("ck_notifications_type"), "notifications", f"type IN ({ORDINARY_TYPES})"
    )
    op.drop_column("sessions", "supports_installments")
