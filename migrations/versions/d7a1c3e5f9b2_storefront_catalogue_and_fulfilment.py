"""storefront catalogue, options, pricing, fulfilment and admin tables

Adds what the public storefront and the admin area need:
- brands; slugs and descriptions for categories; slugs, SKUs, sale
  prices, specifications and a featured flag for products
- product options (item_variants), carried through carts and order lines
- delivery method, fees, promo discounts, tracking and a status copy on orders
- promo codes, the stock ledger, store settings, newsletter subscribers
  and simulated (demo) payments

Existing rows are backfilled: products and categories get slugs, and
orders get their status, subtotal and payment provider.

Revision ID: d7a1c3e5f9b2
Revises: c5d2a8e7f3b9
Create Date: 2026-12-30
"""
import re
import unicodedata

from alembic import op
import sqlalchemy as sa

revision = "d7a1c3e5f9b2"
down_revision = "c5d2a8e7f3b9"
branch_labels = None
depends_on = None


def _slugify(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:120] or "item"


def _backfill_slugs(bind, table):
    taken = set()
    for row_id, name in bind.execute(sa.text(f"SELECT id, name FROM {table} ORDER BY id")).fetchall():
        base = _slugify(name)
        slug, n = base, 1
        while slug in taken:
            n += 1
            slug = f"{base}-{n}"
        taken.add(slug)
        bind.execute(sa.text(f"UPDATE {table} SET slug = :slug WHERE id = :id"), {"slug": slug, "id": row_id})


def upgrade():
    bind = op.get_bind()
    postgres = bind.dialect.name == "postgresql"

    # ---------- new tables ----------
    op.create_table(
        "brands",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False, unique=True),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=300)),
    )
    op.create_index("ix_brands_slug", "brands", ["slug"], unique=True)

    op.create_table(
        "item_variants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("items.id"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("sku", sa.String(length=60)),
        sa.Column("price", sa.Integer()),
        sa.Column("stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("stock >= 0", name="ck_item_variants_stock_nonnegative"),
        sa.CheckConstraint("price IS NULL OR price >= 1", name="ck_item_variants_price_positive"),
    )
    op.create_index("ix_item_variants_item_id", "item_variants", ["item_id"])

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("items.id"), nullable=False),
        sa.Column("variant_id", sa.Integer(), sa.ForeignKey("item_variants.id")),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("stock_after", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=200)),
        sa.Column("order_id", sa.String(length=36)),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_stock_movements_item_id", "stock_movements", ["item_id"])
    op.create_index("ix_stock_movements_order_id", "stock_movements", ["order_id"])
    op.create_index("ix_stock_movements_created_at", "stock_movements", ["created_at"])

    op.create_table(
        "coupons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("description", sa.String(length=200)),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("min_subtotal", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_uses", sa.Integer()),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('percent', 'fixed')", name="ck_coupons_kind_valid"),
        sa.CheckConstraint("value >= 1", name="ck_coupons_value_positive"),
    )
    op.create_index("ix_coupons_code", "coupons", ["code"], unique=True)

    op.create_table(
        "settings",
        sa.Column("key", sa.String(length=60), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )
    op.create_table(
        "newsletter_subscribers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=120), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "demo_payments",
        sa.Column("reference", sa.String(length=100), primary_key=True),
        sa.Column("amount_kobo", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # ---------- categories ----------
    op.add_column("categories", sa.Column("slug", sa.String(length=100)))
    op.add_column("categories", sa.Column("description", sa.String(length=300)))
    op.add_column("categories", sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"))
    _backfill_slugs(bind, "categories")
    op.create_index("ix_categories_slug", "categories", ["slug"], unique=True)

    # ---------- products ----------
    # batch mode: SQLite can't add a foreign key or a check to an
    # existing table, so Alembic rebuilds it there; on PostgreSQL these
    # are ordinary ALTERs.
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("slug", sa.String(length=160)))
        batch.add_column(sa.Column("sku", sa.String(length=60)))
        batch.add_column(sa.Column("specs_json", sa.Text()))
        batch.add_column(sa.Column("compare_at_price", sa.Integer()))
        batch.add_column(sa.Column("brand_id", sa.Integer()))
        batch.add_column(sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_foreign_key("fk_items_brand_id", "brands", ["brand_id"], ["id"])
        batch.create_index("ix_items_brand_id", ["brand_id"])
    _backfill_slugs(bind, "items")
    op.create_index("ix_items_slug", "items", ["slug"], unique=True)
    if postgres:   # SQLite gets these from the model on a fresh database only
        op.create_check_constraint("ck_items_compare_price_positive", "items",
                                   "compare_at_price IS NULL OR compare_at_price >= 1")

    # ---------- carts: one line per (customer, product, option) ----------
    with op.batch_alter_table("cart_items") as batch:
        batch.add_column(sa.Column("variant_id", sa.Integer()))
        batch.create_foreign_key("fk_cart_items_variant_id", "item_variants", ["variant_id"], ["id"])
        batch.drop_constraint("uq_cart_item_user_item", type_="unique")
    op.create_index("uq_cart_item_user_item", "cart_items", ["user_id", "item_id"], unique=True,
                    sqlite_where=sa.text("variant_id IS NULL"), postgresql_where=sa.text("variant_id IS NULL"))
    op.create_index("uq_cart_item_user_item_variant", "cart_items", ["user_id", "item_id", "variant_id"],
                    unique=True, sqlite_where=sa.text("variant_id IS NOT NULL"),
                    postgresql_where=sa.text("variant_id IS NOT NULL"))

    # ---------- order lines ----------
    with op.batch_alter_table("purchases") as batch:
        batch.add_column(sa.Column("variant_id", sa.Integer()))
        batch.add_column(sa.Column("variant_name", sa.String(length=80)))
        batch.create_foreign_key("fk_purchases_variant_id", "item_variants", ["variant_id"], ["id"])
    if postgres:
        op.drop_constraint("ck_purchases_status_valid", "purchases", type_="check")
        op.create_check_constraint("ck_purchases_status_valid", "purchases",
                                   "status IN ('pending', 'shipped', 'fulfilled', 'cancelled')")

    # ---------- orders ----------
    for column in (
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("shipping_method", sa.String(length=20)),
        sa.Column("carrier", sa.String(length=60)),
        sa.Column("tracking_number", sa.String(length=80)),
        sa.Column("shipped_at", sa.DateTime()),
        sa.Column("delivered_at", sa.DateTime()),
        sa.Column("subtotal_kobo", sa.Integer()),
        sa.Column("discount_kobo", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shipping_kobo", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coupon_code", sa.String(length=40)),
        sa.Column("payment_provider", sa.String(length=20)),
    ):
        op.add_column("orders", column)
    op.create_index("ix_orders_status", "orders", ["status"])

    # Backfill: the status every line of the order shares; the subtotal
    # (orders so far had no discount or delivery fee, so it IS the
    # amount); and the gateway (every payment so far went through Paystack).
    bind.execute(sa.text(
        "UPDATE orders SET status = COALESCE("
        "(SELECT MIN(p.status) FROM purchases p WHERE p.order_id = orders.order_id), 'pending')"))
    bind.execute(sa.text("UPDATE orders SET subtotal_kobo = amount_kobo WHERE subtotal_kobo IS NULL"))
    bind.execute(sa.text(
        "UPDATE orders SET payment_provider = 'paystack' WHERE paystack_reference IS NOT NULL"))
    if postgres:
        op.create_check_constraint("ck_orders_status_valid", "orders",
                                   "status IN ('pending', 'shipped', 'fulfilled', 'cancelled')")


def downgrade():
    bind = op.get_bind()
    postgres = bind.dialect.name == "postgresql"

    if postgres:
        op.drop_constraint("ck_orders_status_valid", "orders", type_="check")
    op.drop_index("ix_orders_status", table_name="orders")
    with op.batch_alter_table("orders") as batch:
        for column in ("payment_provider", "coupon_code", "shipping_kobo", "discount_kobo", "subtotal_kobo",
                       "delivered_at", "shipped_at", "tracking_number", "carrier", "shipping_method", "status"):
            batch.drop_column(column)

    # 'shipped' doesn't exist in the older schema: such orders go back to pending.
    bind.execute(sa.text("UPDATE purchases SET status = 'pending' WHERE status = 'shipped'"))
    if postgres:
        op.drop_constraint("ck_purchases_status_valid", "purchases", type_="check")
        op.create_check_constraint("ck_purchases_status_valid", "purchases",
                                   "status IN ('pending', 'fulfilled', 'cancelled')")
    with op.batch_alter_table("purchases") as batch:
        batch.drop_constraint("fk_purchases_variant_id", type_="foreignkey")
        batch.drop_column("variant_name")
        batch.drop_column("variant_id")

    op.drop_index("uq_cart_item_user_item_variant", table_name="cart_items")
    op.drop_index("uq_cart_item_user_item", table_name="cart_items")
    bind.execute(sa.text("DELETE FROM cart_items WHERE variant_id IS NOT NULL"))
    with op.batch_alter_table("cart_items") as batch:
        batch.drop_constraint("fk_cart_items_variant_id", type_="foreignkey")
        batch.drop_column("variant_id")
        batch.create_unique_constraint("uq_cart_item_user_item", ["user_id", "item_id"])

    if postgres:
        op.drop_constraint("ck_items_compare_price_positive", "items", type_="check")
    op.drop_index("ix_items_slug", table_name="items")
    with op.batch_alter_table("items") as batch:
        batch.drop_index("ix_items_brand_id")
        batch.drop_constraint("fk_items_brand_id", type_="foreignkey")
        for column in ("is_featured", "brand_id", "compare_at_price", "specs_json", "sku", "slug"):
            batch.drop_column(column)

    op.drop_index("ix_categories_slug", table_name="categories")
    with op.batch_alter_table("categories") as batch:
        for column in ("sort_order", "description", "slug"):
            batch.drop_column(column)

    for table in ("demo_payments", "newsletter_subscribers", "settings", "coupons", "stock_movements",
                  "item_variants", "brands"):
        op.drop_table(table)
