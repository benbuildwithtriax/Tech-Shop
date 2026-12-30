"""add Paystack payment fields to orders

Revision ID: a7c2e9f4b1d8
Revises: f1d3b8e6a2c4
Create Date: 2026-10-20
"""
from alembic import op
import sqlalchemy as sa

revision = "a7c2e9f4b1d8"
down_revision = "f1d3b8e6a2c4"
branch_labels = None
depends_on = None


def upgrade():
    # New orders start as awaiting_payment (server_default). EXISTING
    # orders are set to 'paid' below: they were placed before payments
    # existed and have already been treated as real orders. If they
    # defaulted to awaiting_payment, the expiry job would cancel them
    # and restock their items 30 minutes after this migration.
    op.add_column("orders", sa.Column("payment_status", sa.String(length=20), nullable=False,
                                      server_default="awaiting_payment"))
    op.add_column("orders", sa.Column("amount_kobo", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("paystack_reference", sa.String(length=100), nullable=True))
    op.add_column("orders", sa.Column("expires_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("paid_at", sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("paystack_transaction_id", sa.String(length=50), nullable=True))
    op.add_column("orders", sa.Column("payment_channel", sa.String(length=30), nullable=True))
    op.create_index("ix_orders_payment_status", "orders", ["payment_status"])
    op.create_index("ix_orders_paystack_reference", "orders", ["paystack_reference"], unique=True)

    # Grandfather existing orders as paid, with their amount filled in
    # from their lines, so totals and stats stay consistent.
    op.execute("""
        UPDATE orders SET
            payment_status = 'paid',
            paid_at = created_at,
            amount_kobo = (
                SELECT COALESCE(SUM(p.price_at_purchase * p.quantity), 0) * 100
                FROM purchases p WHERE p.order_id = orders.order_id
            )
    """)

    if op.get_bind().dialect.name == "postgresql":   # see e4a7c9d2b6f1 for why not SQLite
        op.create_check_constraint(
            "ck_orders_payment_status_valid", "orders",
            "payment_status IN ('awaiting_payment', 'paid', 'expired', 'refund_due')",
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("ck_orders_payment_status_valid", "orders", type_="check")
    op.drop_index("ix_orders_paystack_reference", table_name="orders")
    op.drop_index("ix_orders_payment_status", table_name="orders")
    for column in ("payment_channel", "paystack_transaction_id", "paid_at", "expires_at",
                   "paystack_reference", "amount_kobo", "payment_status"):
        op.drop_column("orders", column)
