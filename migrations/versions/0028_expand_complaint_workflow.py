"""Record complaint revisions, withdrawals and history actors.

Revision ID: 0028
Revises: 0027
"""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("complaints", sa.Column("edited_at", sa.DateTime(timezone=True)))
    op.add_column("complaints", sa.Column("withdrawn_at", sa.DateTime(timezone=True)))
    op.add_column("complaints", sa.Column("tenant_urgency", sa.String()))
    op.add_column(
        "complaints",
        sa.Column("text_revision", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "complaints",
        sa.Column(
            "high_urgency_push_queued",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE complaints SET high_urgency_push_queued = true WHERE ai_urgency = 'high'"
    )
    op.create_check_constraint(
        op.f("ck_complaints_tenant_urgency"),
        "complaints",
        "tenant_urgency IS NULL OR tenant_urgency IN ('low', 'medium', 'high')",
    )
    op.add_column("complaint_status_changes", sa.Column("actor_id", sa.Uuid()))
    op.add_column("complaint_status_changes", sa.Column("event", sa.String()))
    op.create_foreign_key(
        op.f("fk_complaint_status_changes_actor_id_user_accounts"),
        "complaint_status_changes",
        "user_accounts",
        ["actor_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f("ck_complaint_status_changes_event"),
        "complaint_status_changes",
        "event IS NULL OR event IN ('withdrawn')",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_complaint_status_changes_event"),
        "complaint_status_changes",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_complaint_status_changes_actor_id_user_accounts"),
        "complaint_status_changes",
        type_="foreignkey",
    )
    op.drop_column("complaint_status_changes", "event")
    op.drop_column("complaint_status_changes", "actor_id")
    op.drop_constraint(
        op.f("ck_complaints_tenant_urgency"), "complaints", type_="check"
    )
    op.drop_column("complaints", "high_urgency_push_queued")
    op.drop_column("complaints", "text_revision")
    op.drop_column("complaints", "tenant_urgency")
    op.drop_column("complaints", "withdrawn_at")
    op.drop_column("complaints", "edited_at")
