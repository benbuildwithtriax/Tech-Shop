from app.extensions import db


class ItemVariant(db.Model):
    """One purchasable option of a product, e.g. "256 GB" or "Graphite".

    A product either has NO variants (its own price and stock apply) or
    has one or more, in which case the customer must pick one: the
    variant carries the stock, and optionally its own price.

    Item.stock is kept equal to the sum of its active variants' stock
    (services/inventory.sync_item_stock), so every query that only cares
    "is this product available?" keeps reading one column.
    """
    __tablename__ = "item_variants"
    __table_args__ = (
        db.CheckConstraint("stock >= 0", name="ck_item_variants_stock_nonnegative"),
        db.CheckConstraint("price IS NULL OR price >= 1", name="ck_item_variants_price_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    sku = db.Column(db.String(60))
    # NULL = same price as the product.
    price = db.Column(db.Integer, nullable=True)
    stock = db.Column(db.Integer, nullable=False, default=0)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # Retired variants are hidden from the shop but kept, because order
    # lines and stock movements still point at them.
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default="1")

    def effective_price(self):
        return self.price if self.price is not None else self.item.price

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "sku": self.sku,
            "price": self.effective_price(),
            "price_override": self.price,
            "stock": self.stock,
        }
