"""Customer emails about their orders (payment received, refund started).

Rules every sender here follows:
- Called ONLY by the code path that actually made the change (the one
  whose compare-and-set succeeded), so each email goes out exactly once
  even when the browser return and the webhook race.
- Never raises: an email problem (SMTP down, bad config) is logged and
  swallowed. A payment or refund must never fail or roll back because a
  notification couldn't be sent.
"""
from flask import current_app

from app.extensions import db
from app.models.purchase import Purchase
from app.models.user import User
from app.services.email import EmailError, send_email


def _naira(kobo):
    return f"NGN {kobo // 100:,}"   # plain text email: no ₦ glyph issues in any mail client


def _order_link(order):
    return f"{current_app.config['SITE_URL']}/account/orders/{order.order_id}"


def _send(order, subject, body):
    user = db.session.get(User, order.user_id)
    if user is None or user.is_deleted:
        return
    try:
        send_email(to=user.email, subject=subject, body=f"Hi {user.display_name_or_default()},\n\n{body}\n\nTech Shop")
    except EmailError:
        current_app.logger.error("order_email_failed", exc_info=True,
                                 extra={"order_id": order.order_id, "subject": subject})
    except Exception:   # never let a notification break the caller
        current_app.logger.exception("order_email_crashed", extra={"order_id": order.order_id})


def send_payment_received(order):
    lines = Purchase.query.filter_by(order_id=order.order_id).order_by(Purchase.id).all()
    items = "\n".join(
        f"  {p.quantity} x {p.item_name}{f' ({p.variant_name})' if p.variant_name else ''}  "
        f"{_naira(p.price_at_purchase * p.quantity * 100)}" for p in lines)
    if order.discount_kobo:
        items += f"\n  Discount ({order.coupon_code})  -{_naira(order.discount_kobo)}"
    if order.shipping_kobo:
        items += f"\n  Delivery  {_naira(order.shipping_kobo)}"
    delivery = order.delivery_dict()
    address = (
        f"\nDelivering to:\n  {delivery['recipient_name']}\n  {delivery['address_line1']}\n"
        + (f"  {delivery['address_line2']}\n" if delivery.get("address_line2") else "")
        + f"  {delivery['city']}, {delivery['state']}\n  {delivery['phone']}\n"
    ) if delivery else ""
    _send(order, f"Payment received: order #{order.order_id[:8].upper()}",
          f"We've received your payment of {_naira(order.amount_kobo)}. Thank you!\n\n"
          f"Your order:\n{items}\n{address}\n"
          f"We'll let you know when it's on its way. View your order: {_order_link(order)}")


def send_refund_started(order, reason):
    _send(order, f"Refund on its way: order #{order.order_id[:8].upper()}",
          f"{reason}\n\nWe've started a refund of {_naira(order.refund_amount_kobo)} to your original "
          f"payment method. Banks usually take a few working days to show it.\n\n"
          f"View your order: {_order_link(order)}")
