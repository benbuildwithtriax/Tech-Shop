from app.extensions import db
from app.utils.time import utcnow, as_aware_utc
class Purchase(db.Model):
    __tablename__ = "purchases"
    # Same idea as Item's checks. The status list must match
    # ORDER_STATUSES in services/orders.py.
    __table_args__ = (
        db.CheckConstraint("quantity >= 1", name="ck_purchases_quantity_positive"),
        db.CheckConstraint("price_at_purchase >= 1", name="ck_purchases_price_positive"),
        db.CheckConstraint("status IN ('pending', 'shipped', 'fulfilled', 'cancelled')", name="ck_purchases_status_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=True, index=True)
    item = db.relationship("Item")
    item_name = db.Column(db.String(120), nullable=False)
    # The option bought, if the product had options. The NAME is copied
    # (like item_name) so a receipt still reads correctly after the
    # variant is renamed or retired.
    variant_id = db.Column(db.Integer, db.ForeignKey("item_variants.id"), nullable=True)
    variant_name = db.Column(db.String(80), nullable=True)

    # Every Purchase row created in the SAME checkout call shares this
    # value — it's what lets us say "these 3 line items were one order"
    # instead of 3 unrelated purchases that happened to occur together.
    # Foreign key to orders.order_id (the public UUID, not orders.id), so
    # every line provably belongs to a real order with its delivery
    # details, and existing order_id values and URLs stay valid.
    order_id = db.Column(db.String(36), db.ForeignKey("orders.order_id"), nullable=True, index=True)

    quantity = db.Column(db.Integer, nullable=False, default=1)
    price_at_purchase = db.Column(db.Integer, nullable=False)
    purchased_at = db.Column(db.DateTime, default=utcnow)

    # 'pending' (being prepared), 'shipped' (with the courier),
    # 'fulfilled' (delivered) or 'cancelled' (stock restored, order
    # voided). See services/orders.py for the allowed moves. Indexed since the admin
    # orders view will filter/sort by this.
    status = db.Column(db.String(20), nullable=False, default="pending", server_default="pending", index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "item_id": self.item_id,
            "item_name": self.item_name,
            "variant_name": self.variant_name,
            "item_url": self.item.url if self.item and self.item.is_active else None,
            "image_url": self.item.get_image_url() if self.item else None,
            "order_id": self.order_id,
            "quantity": self.quantity,
            "price_at_purchase": self.price_at_purchase,
            "line_total": self.price_at_purchase * self.quantity,
            "purchased_at": as_aware_utc(self.purchased_at).isoformat(),
            "status": self.status,
        }