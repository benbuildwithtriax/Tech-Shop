from app.extensions import db
from app.utils.time import utcnow, as_aware_utc


class Order(db.Model):
    """One row per checkout: who placed it, where it goes, what it cost
    and how it was paid.

    Line items live on Purchase (one row per product), each pointing here
    through Purchase.order_id. `status` below is a copy of the status the
    lines share, kept in step by services/orders.py (the only code that
    changes either), so order-level reports don't have to join the lines.
    """
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    # The public id customers see in URLs and receipts (a UUID string).
    # Purchases reference THIS column, so existing order links keep working.
    order_id = db.Column(db.String(36), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    # Delivery details, captured at checkout and never changed afterwards:
    # a receipt must show where THAT order went, even if the customer
    # moves later. Nullable only because orders placed before this
    # feature existed have no address; checkout requires every field
    # except address_line2 and notes (see DeliverySchema).
    recipient_name = db.Column(db.String(100))
    phone = db.Column(db.String(20))           # normalised: +234XXXXXXXXXX
    address_line1 = db.Column(db.String(200))
    address_line2 = db.Column(db.String(200))
    city = db.Column(db.String(100))
    state = db.Column(db.String(50))           # one of NIGERIAN_STATES
    delivery_notes = db.Column(db.String(300))

    # Fulfilment status, mirrored from the order's lines (see docstring).
    status = db.Column(db.String(20), nullable=False, default="pending", server_default="pending", index=True)
    # 'standard' or 'express' (services/pricing.SHIPPING_METHODS).
    shipping_method = db.Column(db.String(20), nullable=True)
    carrier = db.Column(db.String(60), nullable=True)
    tracking_number = db.Column(db.String(80), nullable=True)
    shipped_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)

    # ------------------------------------------------------------
    # MONEY, all in kobo, fixed at checkout from server-side prices:
    #   amount_kobo = subtotal_kobo - discount_kobo + shipping_kobo
    # ------------------------------------------------------------
    subtotal_kobo = db.Column(db.Integer, nullable=True)
    discount_kobo = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    shipping_kobo = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    coupon_code = db.Column(db.String(40), nullable=True)
    # Which gateway took the payment: 'paystack' (real) or 'demo'
    # (simulated; no money moved). Shown on receipts and in the admin.
    payment_provider = db.Column(db.String(20), nullable=True)

    # ------------------------------------------------------------
    # PAYMENT (see app/services/payments.py)
    #   awaiting_payment -> paid         (the gateway confirmed the exact amount)
    #   awaiting_payment -> expired      (unpaid after the hold window;
    #                                     stock released, lines cancelled)
    #   expired -> paid | refund_due     (paid LATE: paid if the stock could
    #                                     be re-reserved, otherwise refund_due:
    #                                     money received, nothing to ship,
    #                                     so it is refunded automatically)
    # ------------------------------------------------------------
    payment_status = db.Column(db.String(20), nullable=False, default="awaiting_payment",
                               server_default="awaiting_payment", index=True)
    # The total in KOBO (naira × 100), fixed at checkout from the server's
    # prices. A payment counts only if the gateway reports exactly this amount.
    amount_kobo = db.Column(db.Integer, nullable=True)
    # Our id for the CURRENT payment attempt. Each "Pay now" retry gets a
    # new one; gateways require references to be unique. (The column
    # names say "paystack" for historical reasons; they hold whichever
    # gateway's values.)
    paystack_reference = db.Column(db.String(100), unique=True, nullable=True, index=True)
    expires_at = db.Column(db.DateTime, nullable=True)   # end of the stock hold
    paid_at = db.Column(db.DateTime, nullable=True)
    paystack_transaction_id = db.Column(db.String(50), nullable=True)
    payment_channel = db.Column(db.String(30), nullable=True)   # card, bank_transfer, ussd, ...

    # ------------------------------------------------------------
    # REFUND (see services/payments.request_refund)
    #   None -> pending -> processed      (money is on its way back / back)
    #                   -> failed         (the gateway refused or couldn't; an
    #                                      admin can retry, or refund by hand)
    # Separate from payment_status on purpose: the order WAS paid; this
    # tracks what happened to the money afterwards.
    # ------------------------------------------------------------
    refund_status = db.Column(db.String(20), nullable=True)
    refund_amount_kobo = db.Column(db.Integer, nullable=True)
    paystack_refund_id = db.Column(db.String(50), nullable=True)
    refund_requested_at = db.Column(db.DateTime, nullable=True)
    refunded_at = db.Column(db.DateTime, nullable=True)   # when the gateway reported it processed

    __table_args__ = (
        db.CheckConstraint(
            "payment_status IN ('awaiting_payment', 'paid', 'expired', 'refund_due')",
            name="ck_orders_payment_status_valid",
        ),
        db.CheckConstraint(
            "status IN ('pending', 'shipped', 'fulfilled', 'cancelled')",
            name="ck_orders_status_valid",
        ),
        db.CheckConstraint(
            "refund_status IS NULL OR refund_status IN ('pending', 'processed', 'failed')",
            name="ck_orders_refund_status_valid",
        ),
    )

    purchases = db.relationship("Purchase", backref="order", lazy=True)

    @property
    def amount_naira(self):
        return (self.amount_kobo or 0) // 100

    def payment_dict(self):
        """Payment info for API responses (receipt, history, admin)."""
        return {
            "payment_status": self.payment_status,
            "payment_provider": self.payment_provider,
            "amount": self.amount_naira,
            "subtotal": (self.subtotal_kobo if self.subtotal_kobo is not None else self.amount_kobo or 0) // 100,
            "discount": (self.discount_kobo or 0) // 100,
            "shipping": (self.shipping_kobo or 0) // 100,
            "coupon_code": self.coupon_code,
            "expires_at": as_aware_utc(self.expires_at).isoformat() if self.expires_at else None,
            "paid_at": as_aware_utc(self.paid_at).isoformat() if self.paid_at else None,
            "payment_channel": self.payment_channel,
            "refund_status": self.refund_status,
            "refund_amount": (self.refund_amount_kobo or 0) // 100 if self.refund_status else None,
        }

    def fulfilment_dict(self):
        return {
            "status": self.status,
            "shipping_method": self.shipping_method,
            "carrier": self.carrier,
            "tracking_number": self.tracking_number,
            "shipped_at": as_aware_utc(self.shipped_at).isoformat() if self.shipped_at else None,
            "delivered_at": as_aware_utc(self.delivered_at).isoformat() if self.delivered_at else None,
        }

    def delivery_dict(self):
        """The delivery block for API responses, or None for legacy orders
        that were placed before addresses were collected."""
        if not self.address_line1:
            return None
        return {
            "recipient_name": self.recipient_name,
            "phone": self.phone,
            "address_line1": self.address_line1,
            "address_line2": self.address_line2,
            "city": self.city,
            "state": self.state,
            "notes": self.delivery_notes,
        }

    def placed_at_iso(self):
        return as_aware_utc(self.created_at).isoformat()
