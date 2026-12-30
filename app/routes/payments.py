import json

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.order import Order
from app.models.user import User
from app.services.payment_providers import DemoGateway
from app.services.payments import (
    PaymentError, confirm_payment, handle_refund_event, release_expired_holds, start_payment,
    webhook_signature_valid,
)

payments_bp = Blueprint("payments", __name__)


def _own_order(order_id):
    """The order, only if it belongs to the logged-in customer. Anyone
    else gets the same 404 as a nonexistent order, so order ids can't be
    probed."""
    return Order.query.filter_by(order_id=order_id, user_id=int(get_jwt_identity())).first()


# ------------------------------------------------------------
# "Pay now": a fresh checkout for an unpaid order (the
# customer closed the payment page, the card was declined, the gateway
# was briefly unreachable at checkout...). Allowed until the hold expires.
# ------------------------------------------------------------
@payments_bp.route("/orders/<order_id>/pay", methods=["POST"])
@jwt_required()
def pay_order(order_id):
    release_expired_holds()
    order = _own_order(order_id)
    if order is None:
        return jsonify({"message": "Order not found."}), 404

    user = db.session.get(User, order.user_id)
    try:
        authorization_url = start_payment(order, user.email)
    except PaymentError as e:
        return jsonify({"message": e.message, "payment_status": order.payment_status}), e.status_code
    return jsonify({"authorization_url": authorization_url}), 200


# ------------------------------------------------------------
# DEMO PAYMENTS ONLY. The demo payment page (which stands in for a real
# gateway's hosted checkout) reports which outcome the visitor chose.
# Refused unless the simulated provider is the one configured, so this
# can never mark anything paid on a shop that takes real money. After
# this, the page calls /verify like any real return would.
# ------------------------------------------------------------
@payments_bp.route("/demo/<reference>", methods=["GET"])
@jwt_required()
def demo_payment_info(reference):
    if current_app.config["PAYMENT_PROVIDER"] != "demo":
        return jsonify({"message": "Not found."}), 404
    order = Order.query.filter_by(paystack_reference=reference, user_id=int(get_jwt_identity())).first()
    if order is None:
        return jsonify({"message": "Payment not found."}), 404
    return jsonify({"order_id": order.order_id, "reference": reference, **order.payment_dict()}), 200


@payments_bp.route("/demo/<reference>", methods=["POST"])
@jwt_required()
def demo_payment_outcome(reference):
    if current_app.config["PAYMENT_PROVIDER"] != "demo":
        return jsonify({"message": "Not found."}), 404
    order = Order.query.filter_by(paystack_reference=reference, user_id=int(get_jwt_identity())).first()
    if order is None:
        return jsonify({"message": "Payment not found."}), 404
    outcome = (request.get_json(silent=True) or {}).get("outcome")
    if outcome not in ("success", "failed"):
        return jsonify({"message": "outcome must be success or failed."}), 400
    if not DemoGateway.set_outcome(reference, outcome):
        return jsonify({"message": "This demo payment has already been completed."}), 409
    return jsonify({"message": "Recorded.", "reference": reference, "outcome": outcome}), 200


# ------------------------------------------------------------
# Called by the confirmation page when the gateway sends the customer back
# (?reference=...). Being sent back proves nothing by itself: the
# customer may have cancelled. So this asks the gateway directly, via
# confirm_payment(), and reports what was actually recorded.
# ------------------------------------------------------------
@payments_bp.route("/verify", methods=["POST"])
@jwt_required()
def verify_payment():
    reference = str((request.get_json(silent=True) or {}).get("reference") or "")
    order = Order.query.filter_by(paystack_reference=reference, user_id=int(get_jwt_identity())).first()
    if order is None:
        return jsonify({"message": "Payment not found."}), 404

    try:
        order = confirm_payment(reference)
    except PaymentError as e:
        # Couldn't ask the gateway right now; a webhook will still record
        # the payment if it went through.
        return jsonify({"message": e.message, "order_id": order.order_id,
                        "payment_status": order.payment_status}), e.status_code

    return jsonify({"order_id": order.order_id, **order.payment_dict()}), 200


# ------------------------------------------------------------
# WEBHOOK: Paystack's servers tell us about payments directly, so an
# order is recorded as paid even if the customer closed the tab before
# coming back. No login (Paystack isn't a user); the HMAC signature
# proves the request really came from Paystack, and every event is
# re-verified through the API anyway (confirm_payment).
# ------------------------------------------------------------
@payments_bp.route("/webhook", methods=["POST"])
def paystack_webhook():
    raw = request.get_data()   # the EXACT bytes Paystack signed: never re-serialise
    if not webhook_signature_valid(raw, request.headers.get("X-Paystack-Signature", "")):
        current_app.logger.warning("paystack_webhook_bad_signature", extra={"remote_addr": request.remote_addr})
        return jsonify({"message": "Invalid signature."}), 401

    try:
        event = json.loads(raw)
    except ValueError:
        return jsonify({"message": "Invalid JSON."}), 400

    if event.get("event") == "charge.success":
        reference = (event.get("data") or {}).get("reference")
        if reference:
            try:
                confirm_payment(reference)
            except PaymentError:
                # Paystack retries webhooks that don't get a 2xx, so a
                # temporary failure to reach Paystack is reported as such.
                return jsonify({"message": "Temporarily unable to verify."}), 503

    # How refunds we started are going: pending -> processed / failed.
    if str(event.get("event", "")).startswith("refund."):
        handle_refund_event(event["event"], event.get("data") or {})

    # Anything else (transfers, subscriptions...) isn't used: acknowledge
    # it so Paystack doesn't keep retrying.
    return jsonify({"message": "ok"}), 200
