from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models.order import Order
from app.models.purchase import Purchase
from app.schemas import NIGERIAN_STATES
from app.services.orders import STATUS_LABELS
from app.services.payments import release_expired_holds
from app.services.pricing import SHIPPING_METHODS, delivery_estimate

purchases_bp = Blueprint("purchases", __name__)


@purchases_bp.route("/history", methods=["GET"])
@jwt_required()
def purchase_history():
    release_expired_holds()   # so an abandoned order shows as expired, not "pay now"
    user_id = int(get_jwt_identity())
    purchases = (
        Purchase.query
        .filter_by(user_id=user_id)
        .order_by(Purchase.purchased_at.desc())
        .all()
    )
    # Each line also carries its order's payment and refund status (one
    # query for all of them), so the history page can badge orders,
    # offer "Pay now" on unpaid ones and show refunds.
    orders_by_id = {
        o.order_id: o
        for o in Order.query.filter(Order.order_id.in_({p.order_id for p in purchases if p.order_id})).all()
    }
    return jsonify([
        {**p.to_dict(),
         "payment_status": orders_by_id[p.order_id].payment_status if p.order_id in orders_by_id else "paid",
         "refund_status": orders_by_id[p.order_id].refund_status if p.order_id in orders_by_id else None,
         "order_total": orders_by_id[p.order_id].amount_naira if p.order_id in orders_by_id else None,
         "payment_provider": orders_by_id[p.order_id].payment_provider if p.order_id in orders_by_id else None}
        for p in purchases
    ]), 200


# ------------------------------------------------------------
# A single order's full receipt: its line items and where it's being
# delivered, but ONLY if it belongs to the requesting user. That
# ownership check matters: without it, anyone could view anyone else's
# order (and home address) just by guessing or copying a URL.
# ------------------------------------------------------------
@purchases_bp.route("/order/<order_id>", methods=["GET"])
@jwt_required()
def get_order(order_id):
    release_expired_holds()
    user_id = int(get_jwt_identity())
    order = Order.query.filter_by(order_id=order_id, user_id=user_id).first()
    purchases = Purchase.query.filter_by(order_id=order_id, user_id=user_id).order_by(Purchase.id).all()

    if not order or not purchases:
        return jsonify({"message": "Order not found."}), 404

    return jsonify({
        "order_id": order.order_id,
        "placed_at": order.placed_at_iso(),
        "status": purchases[0].status,  # every line shares one status (services/orders.py)
        "lines": [p.to_dict() for p in purchases],
        "delivery": order.delivery_dict(),
        **order.fulfilment_dict(),
        "status": purchases[0].status,
        "status_label": STATUS_LABELS.get(purchases[0].status, purchases[0].status),
        "delivery_estimate": (delivery_estimate(order.shipping_method, order.state)
                              if order.shipping_method in SHIPPING_METHODS else None),
        **order.payment_dict(),
    }), 200


# ------------------------------------------------------------
# What the checkout form needs: the list of states (one source of truth,
# defined in schemas.py next to the validation that enforces it) and
# this customer's most recent delivery details to pre-fill, so a repeat
# customer just confirms instead of retyping. None for a first order.
# ------------------------------------------------------------
@purchases_bp.route("/delivery-options", methods=["GET"])
@jwt_required()
def delivery_options():
    user_id = int(get_jwt_identity())
    last = (
        Order.query
        .filter(Order.user_id == user_id, Order.address_line1.isnot(None))
        .order_by(Order.created_at.desc(), Order.id.desc())
        .first()
    )
    return jsonify({
        "states": list(NIGERIAN_STATES),
        "last_delivery": last.delivery_dict() if last else None,
    }), 200
