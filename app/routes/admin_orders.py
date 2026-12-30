"""Admin API: orders (list, detail, fulfilment status, refunds)."""
from flask import jsonify, request
from marshmallow import ValidationError
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.user import User
from app.routes.admin import admin_bp
from app.schemas import OrderStatusSchema
from app.services.orders import ORDER_STATUSES, STATUS_LABELS, OrderError, change_order_status
from app.services.payments import release_expired_holds, request_refund
from app.utils.decorators import admin_view_required, mask_delivery, mask_email, role_required, viewer_is_demo
from app.utils.time import as_aware_utc

PAYMENT_STATUSES = ("awaiting_payment", "paid", "expired", "refund_due")   # see models/order.py


def _order_summary(order_id, lines, order):
    """One order as the admin sees it. `order` is None only for orders
    that predate the orders table."""
    first = lines[0]
    email = first.user.email if first.user else "Unknown"
    delivery = order.delivery_dict() if order else None
    if viewer_is_demo():
        email, delivery = mask_email(email), mask_delivery(delivery)
    lines_total = sum(p.price_at_purchase * p.quantity for p in lines)
    return {
        "order_id": order_id,
        "buyer_email": email,
        "buyer_id": first.user_id,
        "status": first.status,
        "status_label": STATUS_LABELS.get(first.status, first.status),
        # as_aware_utc: SQLite returns naive datetimes. Without the
        # "+00:00", browsers read the time as LOCAL time.
        "placed_at": as_aware_utc(max(p.purchased_at for p in lines)).isoformat(),
        # What the customer paid: lines, less discount, plus delivery.
        "total": order.amount_naira if order and order.amount_kobo is not None else lines_total,
        "subtotal": lines_total,
        "discount": (order.discount_kobo or 0) // 100 if order else 0,
        "shipping": (order.shipping_kobo or 0) // 100 if order else 0,
        "coupon_code": order.coupon_code if order else None,
        "lines": [
            {
                "id": p.id,
                "item_id": p.item_id,
                "item_name": p.item_name,
                "variant_name": p.variant_name,
                "quantity": p.quantity,
                "unit_price": p.price_at_purchase,
                "line_total": p.price_at_purchase * p.quantity,
            }
            for p in lines
        ],
        "delivery": delivery,   # None for orders placed before delivery details were collected
        "payment_status": order.payment_status if order else "paid",
        "payment_provider": order.payment_provider if order else None,
        "payment_channel": order.payment_channel if order else None,
        "paid_at": as_aware_utc(order.paid_at).isoformat() if order and order.paid_at else None,
        "refund_status": order.refund_status if order else None,
        "shipping_method": order.shipping_method if order else None,
        "carrier": order.carrier if order else None,
        "tracking_number": order.tracking_number if order else None,
        "shipped_at": as_aware_utc(order.shipped_at).isoformat() if order and order.shipped_at else None,
        "delivered_at": as_aware_utc(order.delivered_at).isoformat() if order and order.delivered_at else None,
    }


@admin_bp.route("/orders", methods=["GET"])
@admin_view_required
def get_orders():
    """One entry per ORDER (not per line item), newest first, paginated.

    Query params: page, per_page (max 100), and optional filters:
    status (pending / shipped / fulfilled / cancelled), payment
    (awaiting_payment / paid / expired / refund_due), and q (matches the
    order number, the customer's email or the recipient's name).
    """
    release_expired_holds()   # abandoned orders show as expired, with stock released
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 20, type=int), 1), 100)
    status = request.args.get("status")
    if status and status not in ORDER_STATUSES:
        return jsonify({"message": f"status must be one of: {', '.join(ORDER_STATUSES)}."}), 400
    payment = request.args.get("payment")
    if payment and payment not in PAYMENT_STATUSES:
        return jsonify({"message": f"payment must be one of: {', '.join(PAYMENT_STATUSES)}."}), 400
    text = (request.args.get("q") or "").strip().lower()

    # Step 1: page through ORDER IDS, so a page never cuts an order in
    # half. placed_at = the order's checkout time; id breaks ties so the
    # ordering is stable across pages.
    order_keys = (
        db.session.query(
            Purchase.order_id,
            func.max(Purchase.purchased_at).label("placed_at"),
        )
        .filter(Purchase.order_id.isnot(None))
        .group_by(Purchase.order_id)
    )
    if status:
        # Safe to filter at row level: every line of an order always
        # shares one status (services/orders.py updates them together).
        order_keys = order_keys.filter(Purchase.status == status)
    if payment or text:
        order_keys = order_keys.join(Order, Order.order_id == Purchase.order_id)
    if payment:
        order_keys = order_keys.filter(Order.payment_status == payment)
    if text:
        like = f"%{text}%"
        conditions = [func.lower(Purchase.order_id).like(f"{text}%")]
        if not viewer_is_demo():   # the demo viewer can't probe hidden details by searching
            order_keys = order_keys.join(User, User.id == Purchase.user_id)
            conditions += [func.lower(User.email).like(like),
                           func.lower(func.coalesce(Order.recipient_name, "")).like(like)]
        order_keys = order_keys.filter(or_(*conditions))

    total = order_keys.count()  # number of ORDERS, which is what the pager needs
    page_keys = (
        order_keys
        .order_by(func.max(Purchase.purchased_at).desc(), Purchase.order_id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )
    page_order_ids = [row.order_id for row in page_keys]

    # Step 2: every line for this page's orders in ONE query, with each
    # buyer joined in, instead of a query per order (N+1).
    lines_by_order = {order_id: [] for order_id in page_order_ids}
    if page_order_ids:
        lines = (
            Purchase.query
            .options(joinedload(Purchase.user))
            .filter(Purchase.order_id.in_(page_order_ids))
            .order_by(Purchase.id)
            .all()
        )
        for p in lines:
            lines_by_order[p.order_id].append(p)

    orders_by_id = {
        o.order_id: o for o in Order.query.filter(Order.order_id.in_(page_order_ids)).all()
    } if page_order_ids else {}

    return jsonify({
        "orders": [_order_summary(oid, lines_by_order[oid], orders_by_id.get(oid)) for oid in page_order_ids],
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": (total + per_page - 1) // per_page if total else 0,
        "status": status,
    }), 200


@admin_bp.route("/orders/<order_id>", methods=["GET"])
@admin_view_required
def get_order_detail(order_id):
    release_expired_holds()
    lines = (Purchase.query.options(joinedload(Purchase.user))
             .filter(Purchase.order_id == order_id).order_by(Purchase.id).all())
    if not lines:
        return jsonify({"message": "Order not found."}), 404
    order = Order.query.filter_by(order_id=order_id).first()
    return jsonify(_order_summary(order_id, lines, order)), 200


@admin_bp.route("/orders/<order_id>/status", methods=["PATCH"])
@role_required("admin")
def update_order_status(order_id):
    try:
        validated = OrderStatusSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    new_status = validated["status"]

    # The lifecycle rules (which changes are allowed, restocking on
    # cancel, guarding against two admins acting at once) live in
    # services/orders.py. The route just translates the outcome to HTTP.
    try:
        change_order_status(order_id, new_status, carrier=validated.get("carrier"),
                            tracking_number=validated.get("tracking_number"))
    except OrderError as e:
        db.session.rollback()
        return jsonify({"message": e.message}), e.status_code

    db.session.commit()

    message = f"Order marked as {new_status}."
    refund_naira = None
    refund_status = None
    # Cancelling a PAID order means the customer's money must go back:
    # start the refund right away. The cancellation itself is already
    # committed above, so it stands even if the refund call fails; that's
    # recorded and can be retried.
    order = Order.query.filter_by(order_id=order_id).first()
    if new_status == "cancelled" and order is not None and order.payment_status == "paid":
        refund_naira = order.amount_naira
        request_refund(order, reason="Your order was cancelled.")
        refund_status = order.refund_status
        message = (f"Order cancelled and items restocked. Refund of ₦{refund_naira:,} started."
                   if refund_status in ("pending", "processed") else
                   f"Order cancelled and items restocked, but the refund of ₦{refund_naira:,} couldn't be "
                   "started. Use 'Retry refund', or refund it from your payment provider's dashboard.")

    return jsonify({
        "message": message,
        "order_id": order_id,
        "status": new_status,
        "refund_naira": refund_naira,
        "refund_status": refund_status,
    }), 200


# ------------------------------------------------------------
# Retry a refund that the gateway refused or couldn't be reached for.
# The compare-and-set in request_refund() makes a double click harmless.
# ------------------------------------------------------------
@admin_bp.route("/orders/<order_id>/refund", methods=["POST"])
@role_required("admin")
def retry_refund(order_id):
    order = Order.query.filter_by(order_id=order_id).first()
    if order is None:
        return jsonify({"message": "Order not found."}), 404
    if order.payment_status not in ("paid", "refund_due") or order.refund_status != "failed":
        return jsonify({"message": "There's no failed refund to retry for this order."}), 409
    request_refund(order, reason="Your order was cancelled.")
    ok = order.refund_status in ("pending", "processed")
    return jsonify({
        "message": f"Refund of ₦{order.amount_naira:,} started." if ok
                   else "The refund failed again. Refund it from your payment provider's dashboard instead.",
        "refund_status": order.refund_status,
    }), 200 if ok else 502
