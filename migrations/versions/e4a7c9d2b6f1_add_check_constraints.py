"""add CHECK constraints (price, stock, quantity, rating, status)

Revision ID: e4a7c9d2b6f1
Revises: d9f4b6c2a1e5
Create Date: 2026-10-19

PostgreSQL only. On SQLite, adding a constraint to an existing table
means rebuilding the table, which can't be done safely with foreign-key
enforcement on (the old table can't be dropped while other tables
reference it). SQLite is now only used for the quick local test run,
where create_all() builds the constraints straight from the models
anyway, so nothing is lost by skipping here.
"""
from alembic import op
import sqlalchemy as sa

revision = "e4a7c9d2b6f1"
down_revision = "d9f4b6c2a1e5"
branch_labels = None
depends_on = None

# (constraint name, table, condition). Names match the models'
# CheckConstraint declarations, so `flask db check` sees no drift.
CHECKS = [
    ("ck_items_price_positive", "items", "price >= 1"),
    ("ck_items_stock_nonnegative", "items", "stock >= 0"),
    ("ck_cart_items_quantity_positive", "cart_items", "quantity >= 1"),
    ("ck_purchases_quantity_positive", "purchases", "quantity >= 1"),
    ("ck_purchases_price_positive", "purchases", "price_at_purchase >= 1"),
    ("ck_purchases_status_valid", "purchases", "status IN ('pending', 'fulfilled', 'cancelled')"),
    ("ck_reviews_rating_range", "reviews", "rating BETWEEN 1 AND 5"),
]


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return  # see module docstring

    connection = op.get_bind()
    # Check existing rows FIRST and name the problem. PostgreSQL would
    # refuse anyway, but with an error that doesn't say which rows.
    for name, table, condition in CHECKS:
        bad = connection.execute(sa.text(f"SELECT COUNT(*) FROM {table} WHERE NOT ({condition})")).scalar()
        if bad:
            raise RuntimeError(
                f"Cannot add {name}: {bad} row(s) in {table} violate '{condition}'. "
                "Fix those rows, then re-run the migration."
            )

    for name, table, condition in CHECKS:
        op.create_check_constraint(name, table, condition)


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for name, table, _ in reversed(CHECKS):
        op.drop_constraint(name, table, type_="check")
