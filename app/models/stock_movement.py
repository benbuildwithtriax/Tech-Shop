from app.extensions import db
from app.utils.time import utcnow, as_aware_utc

# Why the stock changed. "sale" and "release" come from checkout and
# from cancelled/expired orders; the rest are admin actions.
MOVEMENT_REASONS = ("sale", "release", "restock", "adjustment", "correction", "damaged", "initial")


class StockMovement(db.Model):
    """An append-only ledger of every stock change: what, how much, why,
    who, and the level afterwards. Written by services/inventory.py in the
    same transaction as the change itself, so the ledger and the stock
    column can't disagree."""
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    variant_id = db.Column(db.Integer, db.ForeignKey("item_variants.id"), nullable=True)
    delta = db.Column(db.Integer, nullable=False)
    stock_after = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(200))
    order_id = db.Column(db.String(36), nullable=True, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    item = db.relationship("Item")
    variant = db.relationship("ItemVariant")
    actor = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "item_id": self.item_id,
            "item_name": self.item.name if self.item else None,
            "variant_name": self.variant.name if self.variant else None,
            "delta": self.delta,
            "stock_after": self.stock_after,
            "reason": self.reason,
            "note": self.note,
            "order_id": self.order_id,
            "actor": self.actor.display_name_or_default() if self.actor else None,
            "created_at": as_aware_utc(self.created_at).isoformat(),
        }
