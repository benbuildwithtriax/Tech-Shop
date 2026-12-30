from app.extensions import db
from app.utils.time import utcnow


class DemoPayment(db.Model):
    """A SIMULATED payment, used only by the demo payment provider
    (services/payment_providers.DemoGateway). No money is involved: the
    row just remembers which outcome the visitor chose on the demo
    payment page, so the normal verify step has something to check."""
    __tablename__ = "demo_payments"

    reference = db.Column(db.String(100), primary_key=True)
    amount_kobo = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="pending")   # pending | success | failed
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
