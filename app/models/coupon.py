from app.extensions import db
from app.utils.time import utcnow, as_aware_utc


class Coupon(db.Model):
    """A promo code entered at checkout. Either a percentage off the
    subtotal or a fixed number of naira; never more than the subtotal
    (services/pricing.py does the arithmetic)."""
    __tablename__ = "coupons"
    __table_args__ = (
        db.CheckConstraint("kind IN ('percent', 'fixed')", name="ck_coupons_kind_valid"),
        db.CheckConstraint("value >= 1", name="ck_coupons_value_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False, index=True)   # stored UPPERCASE
    description = db.Column(db.String(200))
    kind = db.Column(db.String(10), nullable=False)
    value = db.Column(db.Integer, nullable=False)          # percent (1-100) or whole naira
    min_subtotal = db.Column(db.Integer, nullable=False, default=0)
    max_uses = db.Column(db.Integer, nullable=True)        # NULL = unlimited
    used_count = db.Column(db.Integer, nullable=False, default=0)
    expires_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def is_expired(self):
        return self.expires_at is not None and as_aware_utc(self.expires_at) <= utcnow()

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "description": self.description,
            "kind": self.kind,
            "value": self.value,
            "min_subtotal": self.min_subtotal,
            "max_uses": self.max_uses,
            "used_count": self.used_count,
            "expires_at": as_aware_utc(self.expires_at).isoformat() if self.expires_at else None,
            "is_active": self.is_active,
            "is_expired": self.is_expired(),
        }
