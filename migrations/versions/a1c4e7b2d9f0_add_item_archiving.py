"""add item archiving (is_active, archived_at)

Revision ID: a1c4e7b2d9f0
Revises: 592f74d9a833
Create Date: 2026-10-19
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c4e7b2d9f0"
down_revision = "592f74d9a833"
branch_labels = None
depends_on = None


def upgrade():
    # server_default="1" fills is_active for every EXISTING row as part
    # of the same ALTER, so no separate backfill step is needed and the
    # NOT NULL constraint holds from the first moment the column exists.
    # Every current product stays visible.
    op.add_column(
        "items",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
    )
    op.add_column("items", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_items_is_active", "items", ["is_active"])


def downgrade():
    # Reverse order of upgrade(). Archived items become visible again
    # after a downgrade, because the old schema has no way to hide them.
    op.drop_index("ix_items_is_active", table_name="items")
    op.drop_column("items", "archived_at")
    op.drop_column("items", "is_active")
