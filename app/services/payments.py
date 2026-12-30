"""Payments: starting one, confirming it, refunding it, and releasing
stock held by orders that were never paid.

The one rule everything here follows: an order is marked paid ONLY after
asking the gateway directly (services/payment_providers.py) and getting
back status=success for EXACTLY the amount and currency we expect. A
browser redirect or a webhook is only a hint to go and check; neither is
ever trusted on its own.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from flask import current_app
from sqlalchemy import update

from app.extensions import db
from app.models.coupon import Coupon
from app.models.order import Order
from app.models.purchase import Purchase
from app.services import inventory
from app.services.notifications import send_payment_received, send_refund_started
from app.services.orders import OrderError, change_order_status
from app.services.payment_providers import PaymentError, gateway, provider_name
from app.utils.time import utcnow, as_aware_utc

__all__ = ["PaymentError"]


# ------------------------------------------------------------
# AT CHECKOUT
# ------------------------------------------------------------
def prepare_order_for_payment(order, purchases):
    """Fixes the amount and the end of the stock hold on a new order.
    Called by checkout in the SAME transaction that creates the order."""
    subtotal_kobo = sum(p.price_at_purchase * p.quantity for p in purchases) * 100
    if order.subtotal_kobo is None:
        order.subtotal_kobo = subtotal_kobo
    order.amount_kobo = order.subtotal_kobo - (order.discount_kobo or 0) + (order.shipping_kobo or 0)
    order.expires_at = utcnow() + timedelta(minutes=current_app.config["PAYMENT_HOLD_MINUTES"])
    order.payment_status = "awaiting_payment"


def start_payment(order, email):
    """Creates a fresh gateway transaction for an unpaid order and returns
    the checkout URL to send the customer to.

    A NEW reference every time: gateways refuse to reuse one, and it
    keeps each attempt (abandoned, retried) separately traceable. The
    reference is saved before calling the gateway, so a webhook that
    arrives very quickly can always find its order.
    """
    if order.payment_status != "awaiting_payment":
        raise PaymentError({
            "paid": "This order has already been paid.",
            "expired": "This order expired before it was paid. Please place it again.",
            "refund_due": "This order has already been paid.",
        }.get(order.payment_status, "This order can't be paid."), 409)
    if order.expires_at and as_aware_utc(order.expires_at) <= utcnow():
        release_expired_holds()
        raise PaymentError("This order expired before it was paid. Please place it again.", 409)

    order.paystack_reference = f"ts-{order.order_id[:8]}-{secrets.token_hex(5)}"
    order.payment_provider = provider_name()
    db.session.commit()

    return gateway().initialize(
        email=email,
        amount_kobo=order.amount_kobo,
        reference=order.paystack_reference,
        # The gateway sends the customer back here with ?reference=... appended.
        callback_url=f"{current_app.config['SITE_URL']}/checkout/complete",
        metadata={"order_id": order.order_id},
    )


# ------------------------------------------------------------
# CONFIRMING (browser return AND webhook both end up here)
# ------------------------------------------------------------
def confirm_payment(reference):
    """Asks the gateway about `reference` and records the result.

    Returns the Order (or None for an unknown reference). Safe to call any
    number of times, from the browser return and the webhook at once:
    every state change is a compare-and-set UPDATE, so an order is only
    ever marked paid once.
    """
    order = Order.query.filter_by(paystack_reference=reference).first()
    if order is None:
        return None
    if order.payment_status in ("paid", "refund_due"):
        return order   # already recorded: nothing to do

    data = gateway().verify(reference)

    if data.get("status") != "success":
        return order   # abandoned / failed / still pending: leave it unpaid

    # Exactly the amount and currency we asked for, for exactly this
    # reference. Anything else is either tampering or a bug, so it is
    # NOT accepted as payment and is logged loudly for a human.
    if (data.get("amount") != order.amount_kobo or data.get("currency") != "NGN"
            or data.get("reference") != reference):
        current_app.logger.error("payment_mismatch", extra={
            "order_id": order.order_id, "reference": reference,
            "expected_kobo": order.amount_kobo, "paystack_amount": data.get("amount"),
            "paystack_currency": data.get("currency"),
        })
        return order

    paid_fields = {
        "paid_at": utcnow(),
        "paystack_transaction_id": str(data.get("id") or ""),
        "payment_channel": data.get("channel"),
    }

    if order.payment_status == "awaiting_payment":
        if _set_payment_status(order, "awaiting_payment", "paid", paid_fields):
            db.session.commit()
            db.session.refresh(order)
            send_payment_received(order)   # only the request that recorded it sends the email
        else:
            db.session.rollback()
    elif order.payment_status == "expired":
        _accept_late_payment(order, paid_fields)

    db.session.refresh(order)
    return order


def _set_payment_status(order, expected, new_status, extra_fields=None):
    """Compare-and-set: changes the status only if it's still `expected`.
    Returns True if THIS call made the change.

    Does NOT commit. The caller decides, because sometimes other changes
    (stock re-reservation) must be committed WITH it, or rolled back if
    it didn't match."""
    result = db.session.execute(
        update(Order)
        .where(Order.id == order.id, Order.payment_status == expected)
        .values(payment_status=new_status, **(extra_fields or {}))
    )
    return result.rowcount == 1


def _accept_late_payment(order, paid_fields):
    """The customer paid AFTER the hold expired, so their stock went back
    on sale. Try to reserve it again; if every line still has stock, the
    order goes ahead as normal. If not, the money is in, but there's
    nothing to send: mark refund_due and refund it. All or nothing:
    either every line is re-reserved or none is."""
    lines = Purchase.query.filter_by(order_id=order.order_id).all()
    reserved_all = True
    for line in lines:
        if line.item_id is None:
            reserved_all = False
            break
        if not inventory.take_stock(line.item_id, line.variant_id, line.quantity, order_id=order.order_id):
            reserved_all = False
            break

    if not reserved_all:
        db.session.rollback()   # undo any lines already re-reserved above
        if _set_payment_status(order, "expired", "refund_due", paid_fields):
            db.session.commit()
            db.session.refresh(order)
            current_app.logger.warning("late_payment_refund_due", extra={"order_id": order.order_id})
            # The money arrived but there's nothing to send: give it back
            # straight away instead of waiting for an admin to notice.
            request_refund(order, reason="Your payment arrived after your reservation ended, "
                                         "and the items had sold out in the meantime.")
        return

    Purchase.query.filter_by(order_id=order.order_id).update(
        {Purchase.status: "pending"}, synchronize_session=False)
    if _set_payment_status(order, "expired", "paid", {**paid_fields, "status": "pending"}):
        db.session.commit()      # stock, lines and status together
        db.session.refresh(order)
        send_payment_received(order)
    else:
        db.session.rollback()    # someone else handled it in the meantime: undo our reservation


# ------------------------------------------------------------
# WEBHOOK SIGNATURE
# ------------------------------------------------------------
def webhook_signature_valid(raw_body, signature):
    """Paystack signs each webhook with HMAC-SHA512 of the RAW request
    body, keyed with our secret key. compare_digest takes the same time
    whatever the input, so the check leaks nothing about the expected value."""
    secret = current_app.config["PAYSTACK_SECRET_KEY"]
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)


# ------------------------------------------------------------
# RELEASING EXPIRED HOLDS
# ------------------------------------------------------------
def release_expired_holds():
    """Expires unpaid orders past their hold: lines cancelled, stock back.

    Runs from the `flask expire-orders` command (schedule it every few
    minutes) AND at the start of the requests where stale stock would
    matter (catalog, checkout, history, admin). The cheap, indexed query
    finds nothing on most requests, and expiry never depends on the
    scheduler alone.
    """
    stale = (Order.query
             .filter(Order.payment_status == "awaiting_payment", Order.expires_at < utcnow())
             .all())
    released = 0
    for order in stale:
        # Claim the order (compare-and-set) and cancel its lines in ONE
        # transaction, so two requests running this at the same moment
        # can't both restock it, and a crash can't leave it half-done.
        if not _set_payment_status(order, "awaiting_payment", "expired"):
            db.session.rollback()
            continue
        try:
            change_order_status(order.order_id, "cancelled")   # restocks each line exactly once
        except OrderError:
            pass   # lines weren't pending (e.g. an admin already cancelled): stock already handled
        # The promo code wasn't used after all: give the use back.
        if order.coupon_code:
            db.session.execute(
                update(Coupon).where(Coupon.code == order.coupon_code, Coupon.used_count > 0)
                .values(used_count=Coupon.used_count - 1))
        db.session.commit()
        released += 1
    return released


# ------------------------------------------------------------
# REFUNDS
# ------------------------------------------------------------
REFUNDABLE = ("paid", "refund_due")


def request_refund(order, reason):
    """Asks the gateway to refund the FULL amount of a paid order.

    Called after the order's own change (cancellation, refund_due) has
    already been committed: that change stands even if the refund call
    fails, because stock and status are correct either way. A failed call
    is recorded as refund_status='failed' (logged, and shown to the admin
    with a Retry button); it never raises.

    Claimed with a compare-and-set first (refund_status NULL/failed ->
    pending), so a double click or a retry racing a webhook can't refund
    the same order twice.
    """
    if order.payment_status not in REFUNDABLE or not order.paystack_reference:
        return False
    claimed = db.session.execute(
        update(Order)
        .where(Order.id == order.id,
               (Order.refund_status.is_(None)) | (Order.refund_status == "failed"))
        .values(refund_status="pending", refund_amount_kobo=order.amount_kobo, refund_requested_at=utcnow())
    ).rowcount == 1
    db.session.commit()
    if not claimed:
        return False   # already pending or processed

    try:
        data = gateway().refund(
            reference=order.paystack_reference,
            amount_kobo=order.amount_kobo,
            note=f"Tech Shop order {order.order_id}: {reason}"[:200],
        )
    except PaymentError as exc:
        order.refund_status = "failed"
        db.session.commit()
        current_app.logger.error("refund_request_failed", extra={"order_id": order.order_id, "error": exc.message})
        return False

    order.paystack_refund_id = str(data.get("id") or "")
    if data.get("status") == "processed":   # occasionally instant
        order.refund_status, order.refunded_at = "processed", utcnow()
    db.session.commit()
    send_refund_started(order, reason)
    return True


def handle_refund_event(event, data):
    """refund.pending / refund.processing / refund.processed / refund.failed
    webhooks: Paystack telling us how a refund we started is going.

    The order is found by the ORIGINAL transaction reference. Only our
    own refunds (refund_status already set) are updated."""
    reference = data.get("transaction_reference") or (data.get("transaction") or {}).get("reference")
    order = Order.query.filter_by(paystack_reference=reference).first() if reference else None
    if order is None or order.refund_status is None:
        return
    new_status = {"refund.processed": "processed", "refund.failed": "failed"}.get(event, "pending")
    if order.refund_status == "processed":
        return   # final: a late or duplicate event never moves it backwards
    order.refund_status = new_status
    if new_status == "processed":
        order.refunded_at = utcnow()
    db.session.commit()
    current_app.logger.info("refund_status_updated", extra={"order_id": order.order_id, "refund_status": new_status})
