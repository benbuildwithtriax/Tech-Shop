"""index foreign-key columns

Revision ID: d9f4b6c2a1e5
Revises: c3e8a5d1f7b2
Create Date: 2026-10-19

SQLite (unlike, say, MySQL) does NOT index foreign-key columns
automatically. Without these, "all reviews for item 7" or "user 3's
purchases" scans the whole table, which is fine at 5 rows and slow at
50,000. Columns that already LEAD a composite unique index are skipped,
because that index serves them too: cart_items/wishlist_items/reviews
(user_id, ...) and review_likes (user_id, ...).
"""
from alembic import op

revision = "d9f4b6c2a1e5"
down_revision = "c3e8a5d1f7b2"
branch_labels = None
depends_on = None

# (table, column) pairs. Index names follow SQLAlchemy's default
# "ix_<table>_<column>", matching index=True on the model columns, so
# `flask db check` sees the models and the database as identical.
INDEXED_COLUMNS = [
    ("cart_items", "item_id"),
    ("wishlist_items", "item_id"),
    ("reviews", "item_id"),
    ("review_likes", "review_id"),
    ("purchases", "user_id"),
    ("purchases", "item_id"),
    ("item_images", "item_id"),
    ("password_reset_tokens", "user_id"),
    ("items", "category_id"),
]


def upgrade():
    for table, column in INDEXED_COLUMNS:
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table, column in reversed(INDEXED_COLUMNS):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
