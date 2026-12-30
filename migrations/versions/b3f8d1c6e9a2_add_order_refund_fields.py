"""add refund tracking fields to orders

Revision ID: b3f8d1c6e9a2
Revises: a7c2e9f4b1d8
Create Date: 2026-10-20
"""
from alembic import op
import sqlalchemy as sa

revision = "b3f8d1c6e9a2"
down_revision = "a7c2e9f4b1d8"
branch_labels = None
depends_on = None


def upgrade():
    # All nullable: no existing order has had a refund through the API
    # (refunds were manual until now), so NULL = "no refund" is correct
    # for every current row.
    op.add_column("orders", sa.Column("refund_status", sa.String(length=20), nullable=True))
    op.add_column("orders", sa.Column("refund_amount_kobo", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("paystack_refund_id", sa.String(length=50), nullable=True))
    op.add_column("orders", sa.Column("refund_requested_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("refunded_at", sa.DateTime(), nullable=True))
    if op.get_bind().dialect.name == "postgresql":   # see e4a7c9d2b6f1 for why not SQLite
        op.create_check_constraint(
            "ck_orders_refund_status_valid", "orders",
            "refund_status IS NULL OR refund_status IN ('pending', 'processed', 'failed')",
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("ck_orders_refund_status_valid", "orders", type_="check")
    for column in ("refunded_at", "refund_requested_at", "paystack_refund_id", "refund_amount_kobo", "refund_status"):
        op.drop_column("orders", column)
