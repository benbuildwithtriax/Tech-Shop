import json

from app.extensions import db
from app.utils.time import utcnow, as_aware_utc

PLACEHOLDER_IMAGE = "/static/img/placeholder.svg"


class Item(db.Model):
    __tablename__ = "items"
    # Database-level guarantees (PostgreSQL enforces them). The schemas
    # validate first with friendly messages; these stop any code path
    # that skips them, e.g. a buggy script or a hand-written UPDATE, from
    # storing a free product or negative stock.
    __table_args__ = (
        db.CheckConstraint("price >= 1", name="ck_items_price_positive"),
        db.CheckConstraint("stock >= 0", name="ck_items_stock_nonnegative"),
        db.CheckConstraint("compare_at_price IS NULL OR compare_at_price >= 1",
                           name="ck_items_compare_price_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    # URL identifier for /product/<slug>. Unique; generated from the name
    # (services/catalog.unique_slug). Nullable only for rows that predate
    # the column: the migration backfills them.
    slug = db.Column(db.String(160), unique=True, nullable=True, index=True)
    sku = db.Column(db.String(60), nullable=True)
    description = db.Column(db.String(500))     # one or two sentences: cards, meta description
    details = db.Column(db.Text)                # the long description on the product page
    # JSON list of {"label": ..., "value": ...}, shown as the spec table.
    specs_json = db.Column(db.Text)
    price = db.Column(db.Integer, nullable=False)
    # The "was" price. When set and higher than `price`, the product is
    # on sale and the difference is shown as the saving.
    compare_at_price = db.Column(db.Integer, nullable=True)
    stock = db.Column(db.Integer, nullable=False, default=0)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True, index=True)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id"), nullable=True, index=True)
    is_featured = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    created_at = db.Column(db.DateTime, default=utcnow)

    # Archive flag instead of a hard delete once an item has history.
    # Purchase rows are order/financial records and Review rows are
    # public content, and both point at this row. Archived items vanish
    # from the shop but the history that references them stays intact.
    # Indexed because every customer-facing query filters on it.
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default="1", index=True)
    archived_at = db.Column(db.DateTime, nullable=True)  # audit only: nothing branches on it

    # order_by means `item.images` always comes back cover-first.
    # cascade="all, delete-orphan" removes gallery rows with the item.
    images = db.relationship(
        "ItemImage",
        backref="item",
        order_by="ItemImage.display_order",
        cascade="all, delete-orphan",
    )
    variants = db.relationship(
        "ItemVariant",
        backref="item",
        order_by="ItemVariant.sort_order",
        cascade="all, delete-orphan",
    )

    @classmethod
    def get_active(cls, item_id):
        """The lookup every customer-facing route uses: returns the item
        only if it exists AND isn't archived, else None. One helper, so
        "archived means gone from the shop" can't be forgotten on a
        single route."""
        item = db.session.get(cls, item_id)
        return item if item and item.is_active else None

    # ---------- derived values ----------
    @property
    def specs(self):
        if not self.specs_json:
            return []
        try:
            value = json.loads(self.specs_json)
        except ValueError:
            return []
        return value if isinstance(value, list) else []

    @specs.setter
    def specs(self, rows):
        self.specs_json = json.dumps(rows or [], ensure_ascii=False)

    @property
    def active_variants(self):
        return [v for v in self.variants if v.is_active]

    @property
    def on_sale(self):
        return self.compare_at_price is not None and self.compare_at_price > self.price

    @property
    def discount_percent(self):
        if not self.on_sale:
            return 0
        return round((self.compare_at_price - self.price) * 100 / self.compare_at_price)

    @property
    def url(self):
        return f"/product/{self.slug}" if self.slug else f"/product/{self.id}"

    def get_image_url(self):
        """The one image to show for this product: the cover shot (lowest
        display_order), or a neutral placeholder if it has no images yet.
        CartItem, Purchase and WishlistItem all go through here."""
        if self.images:
            return self.images[0].image_url
        return PLACEHOLDER_IMAGE

    def _compute_rating(self):
        # Only used when the caller didn't batch this (a single item).
        # Listings pass precomputed values in, to avoid N+1 queries.
        from sqlalchemy import func
        from app.models.review import Review
        avg, count = (
            db.session.query(func.avg(Review.rating), func.count(Review.id))
            .filter(Review.item_id == self.id)
            .first()
        )
        # float(): PostgreSQL returns AVG() as Decimal.
        return (round(float(avg), 1) if avg is not None else None, count or 0)

    def to_dict(self, rating_avg=None, review_count=None, cover_image_url=None, include_images=False):
        if rating_avg is None and review_count is None:
            rating_avg, review_count = self._compute_rating()
        elif review_count is None:
            review_count = 0

        # cover_image_url lets listings pass in a batch-fetched value so
        # the grid never does one query per item to find its cover shot.
        image_url = cover_image_url if cover_image_url is not None else self.get_image_url()

        data = {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "url": self.url,
            "sku": self.sku,
            "description": self.description,
            "details": self.details,
            "price": self.price,
            "compare_at_price": self.compare_at_price if self.on_sale else None,
            "discount_percent": self.discount_percent,
            "stock": self.stock,
            "image_url": image_url,
            "created_at": as_aware_utc(self.created_at).isoformat(),
            "category_id": self.category_id,
            "category_name": self.category.name if self.category else "Uncategorized",
            "category_slug": self.category.slug if self.category else None,
            "brand_id": self.brand_id,
            "brand_name": self.brand.name if self.brand else None,
            "brand_slug": self.brand.slug if self.brand else None,
            "is_featured": self.is_featured,
            "is_active": self.is_active,
            "rating_avg": rating_avg,
            "review_count": review_count,
        }

        # Only single-product responses need the gallery, the options and
        # the spec table; shipping them with every card would be waste.
        if include_images:
            data["images"] = [img.to_dict() for img in self.images]
            data["variants"] = [v.to_dict() for v in self.active_variants]
            data["specs"] = self.specs

        return data
