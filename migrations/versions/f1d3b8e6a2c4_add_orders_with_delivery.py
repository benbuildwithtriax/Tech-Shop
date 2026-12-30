"""add orders table with delivery details; link purchases to it

Revision ID: f1d3b8e6a2c4
Revises: e4a7c9d2b6f1
Create Date: 2026-10-19
"""
from alembic import op
import sqlalchemy as sa

revision = "f1d3b8e6a2c4"
down_revision = "e4a7c9d2b6f1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("recipient_name", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("address_line1", sa.String(length=200), nullable=True),
        sa.Column("address_line2", sa.String(length=200), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=50), nullable=True),
        sa.Column("delivery_notes", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_orders_order_id", "orders", ["order_id"], unique=True)
    op.create_index("ix_orders_user_id", "orders", ["user_id"])

    # BACKFILL: one Order per existing order_id, so past orders keep
    # working (receipts, admin list) and the foreign key below has a row
    # to point at. They get no address: those orders were placed before
    # addresses were collected, and the API reports delivery as null.
    op.execute("""
        INSERT INTO orders (order_id, user_id, created_at)
        SELECT order_id, MIN(user_id), COALESCE(MIN(purchased_at), CURRENT_TIMESTAMP)
        FROM purchases
        WHERE order_id IS NOT NULL
        GROUP BY order_id
    """)

    # Every purchase line must now belong to a real order. PostgreSQL
    # only, for the same reason as the CHECK constraints in e4a7c9d2b6f1:
    # on SQLite this needs a full table rebuild.
    if op.get_bind().dialect.name == "postgresql":
        op.create_foreign_key(
            "fk_purchases_order_id_orders", "purchases", "orders", ["order_id"], ["order_id"],
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("fk_purchases_order_id_orders", "purchases", type_="foreignkey")
    op.drop_index("ix_orders_user_id", table_name="orders")
    op.drop_index("ix_orders_order_id", table_name="orders")
    op.drop_table("orders")  # delivery details are lost on downgrade: the old schema had nowhere to keep them
