from app.extensions import db
from app.utils.time import utcnow


class WishlistItem(db.Model):
    __tablename__ = "wishlist_items"
    __table_args__ = (
        db.UniqueConstraint("user_id", "item_id", name="uq_wishlist_item_user_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    added_at = db.Column(db.DateTime, default=utcnow)

    item = db.relationship("Item")
    user = db.relationship("User", backref=db.backref("wishlist_items", lazy=True))

    def to_dict(self):
        return {
            "id": self.id,
            "item_id": self.item_id,
            "item_name": self.item.name,
            "item_url": self.item.url,
            "has_variants": bool(self.item.active_variants),
            "compare_at_price": self.item.compare_at_price if self.item.on_sale else None,
            "image_url": self.item.get_image_url(),
            "price": self.item.price,
            "in_stock": self.item.stock > 0,
            "stock": self.item.stock,
        }