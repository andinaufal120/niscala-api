"""Store property address verification metadata.

Revision ID: 0028_address
Revises: 0027
"""

import sqlalchemy as sa
from alembic import op

revision = "0028_address"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("address_provider", sa.String()))
    op.add_column("properties", sa.Column("address_place_id", sa.String()))
    op.add_column(
        "properties", sa.Column("address_verified_at", sa.DateTime(timezone=True))
    )


def downgrade() -> None:
    op.drop_column("properties", "address_verified_at")
    op.drop_column("properties", "address_place_id")
    op.drop_column("properties", "address_provider")
