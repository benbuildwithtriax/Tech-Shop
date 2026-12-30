from app.extensions import db
from app.utils.time import utcnow

class CartItem(db.Model):
    __tablename__ = "cart_items"
    # One row per (customer, product, option). Two partial unique indexes
    # rather than one constraint, because a plain UNIQUE treats every NULL
    # variant_id as different and would allow duplicate rows for products
    # without options.
    __table_args__ = (
        db.Index("uq_cart_item_user_item", "user_id", "item_id", unique=True,
                 sqlite_where=db.text("variant_id IS NULL"), postgresql_where=db.text("variant_id IS NULL")),
        db.Index("uq_cart_item_user_item_variant", "user_id", "item_id", "variant_id", unique=True,
                 sqlite_where=db.text("variant_id IS NOT NULL"), postgresql_where=db.text("variant_id IS NOT NULL")),
        db.CheckConstraint("quantity >= 1", name="ck_cart_items_quantity_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    # The chosen option, for products that have them (see ItemVariant).
    variant_id = db.Column(db.Integer, db.ForeignKey("item_variants.id"), nullable=True)

    # How many of this item the user wants — this is the whole reason
    # a cart needs its own table instead of just a boolean "in cart or not."
    quantity = db.Column(db.Integer, nullable=False, default=1)

    added_at = db.Column(db.DateTime, default=utcnow)

    item = db.relationship("Item")
    variant = db.relationship("ItemVariant")
    user = db.relationship("User", backref=db.backref("cart_items", lazy=True))

    @property
    def unit_price(self):
        return self.variant.effective_price() if self.variant else self.item.price

    @property
    def available_stock(self):
        return self.variant.stock if self.variant else self.item.stock

    def to_dict(self):
        return {
            "id": self.id,
            "item_id": self.item_id,
            "variant_id": self.variant_id,
            "variant_name": self.variant.name if self.variant else None,
            "item_name": self.item.name,
            "item_url": self.item.url,
            "image_url": self.item.get_image_url(),
            "unit_price": self.unit_price,
            "compare_at_price": self.item.compare_at_price if self.item.on_sale and not self.variant else None,
            "quantity": self.quantity,
            "line_total": self.unit_price * self.quantity,
            "available_stock": self.available_stock,
        }
