from flask import Blueprint, current_app, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, verify_jwt_in_request
from marshmallow import EXCLUDE, ValidationError
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.cart_item import CartItem
from app.models.order import Order
from app.models.user import User
from app.schemas import AddToCartSchema, UpdateCartItemSchema, DeliverySchema
from app.services.payments import PaymentError, prepare_order_for_payment, release_expired_holds, start_payment
from app.services.pricing import SHIPPING_METHODS, PricingError, describe_line, price_lines, resolve_line
from app.services.purchases import fulfill_purchase, PurchaseError

cart_bp = Blueprint("cart", __name__)

MAX_GUEST_LINES = 50
# Lines kept in a visitor's browser may carry display fields (name,
# price...). Only the ids and quantity are ever read from them
# (AddToCartSchema with unknown=EXCLUDE); prices come from the database.


def _existing_line(user_id, item_id, variant_id):
    return CartItem.query.filter_by(user_id=user_id, item_id=item_id, variant_id=variant_id).first()


def _add_line(user_id, item, variant, quantity, *, cap_to_stock=False):
    """Adds `quantity` of a product (option) to the user's cart, merging
    into the existing line if there is one. Returns (cart_item, error).

    cap_to_stock: used when merging a guest cart after login. Rather than
    refuse, take as many as are available.
    """
    variant_id = variant.id if variant else None
    stock = variant.stock if variant else item.stock
    existing = _existing_line(user_id, item.id, variant_id)

    wanted = (existing.quantity if existing else 0) + quantity
    if wanted > stock:
        if not cap_to_stock:
            return None, f"Only {stock} in stock."
        wanted = stock
    if wanted < 1:
        return None, f"{item.name} is out of stock."

    if existing:
        existing.quantity = wanted
        db.session.commit()
        return existing, None

    # Two rapid "add to cart" clicks for the same product can both pass
    # the lookup above before either commits. The unique index on
    # (user, product, option) is what actually stops a duplicate row;
    # this turns that race into a clean merge instead of a 500.
    entry = CartItem(user_id=user_id, item_id=item.id, variant_id=variant_id, quantity=wanted)
    db.session.add(entry)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = _existing_line(user_id, item.id, variant_id)
        total = min(existing.quantity + quantity, stock) if cap_to_stock else existing.quantity + quantity
        if total > stock:
            return None, f"Only {stock} in stock."
        existing.quantity = total
        db.session.commit()
        return existing, None
    return entry, None


@cart_bp.route("", methods=["GET"])
@jwt_required()
def get_cart():
    user_id = int(get_jwt_identity())
    cart_items = CartItem.query.filter_by(user_id=user_id).order_by(CartItem.id).all()
    return jsonify([ci.to_dict() for ci in cart_items]), 200


@cart_bp.route("/add", methods=["POST"])
@jwt_required()
def add_to_cart():
    user_id = int(get_jwt_identity())
    try:
        validated = AddToCartSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    try:
        item, variant = resolve_line(validated["item_id"], validated["variant_id"])
    except PricingError as err:
        message = "Item not found." if err.status_code == 404 and validated["variant_id"] is None else err.message
        return jsonify({"message": message, "code": err.code}), err.status_code

    entry, error = _add_line(user_id, item, variant, validated["quantity"])
    if error:
        return jsonify({"message": error}), 400
    return jsonify({"message": "Added to cart.", "cart_item": entry.to_dict()}), 201


@cart_bp.route("/merge", methods=["POST"])
@jwt_required()
def merge_guest_cart():
    """Folds the cart a visitor built before signing in into their
    account's cart. Lines that are no longer available are skipped and
    quantities are capped at what's in stock; the response says what
    happened so nothing disappears silently."""
    user_id = int(get_jwt_identity())
    lines = (request.get_json(silent=True) or {}).get("lines")
    if not isinstance(lines, list) or len(lines) > MAX_GUEST_LINES:
        return jsonify({"message": "Invalid cart."}), 400

    merged, skipped = 0, []
    for line in lines:
        try:
            validated = AddToCartSchema(unknown=EXCLUDE).load(line if isinstance(line, dict) else {})
            item, variant = resolve_line(validated["item_id"], validated["variant_id"])
        except (ValidationError, PricingError):
            skipped.append("An item in your cart is no longer available.")
            continue
        entry, error = _add_line(user_id, item, variant, validated["quantity"], cap_to_stock=True)
        if error:
            skipped.append(error)
        else:
            merged += 1
    cart_items = CartItem.query.filter_by(user_id=user_id).order_by(CartItem.id).all()
    return jsonify({"merged": merged, "skipped": skipped, "cart": [ci.to_dict() for ci in cart_items]}), 200


@cart_bp.route("/quote", methods=["POST"])
@limiter.limit("60 per minute")
def quote():
    """Prices a cart: lines, subtotal, promo discount, delivery, total.

    Signed-in customers are quoted for their saved cart. Visitors send
    their browser-held cart as {"lines": [{item_id, variant_id,
    quantity}]}; every price and stock level in the answer comes from
    the database, never from the request.

    Optional: shipping_method, coupon_code, state.
    """
    body = request.get_json(silent=True) or {}
    verify_jwt_in_request(optional=True)
    identity = get_jwt_identity()

    described, removed = [], []
    if identity is not None:
        release_expired_holds()
        for ci in CartItem.query.filter_by(user_id=int(identity)).order_by(CartItem.id).all():
            described.append({**ci.to_dict()})
    else:
        lines = body.get("lines")
        if not isinstance(lines, list) or len(lines) > MAX_GUEST_LINES:
            return jsonify({"message": "Invalid cart."}), 400
        for line in lines:
            try:
                validated = AddToCartSchema(unknown=EXCLUDE).load(line if isinstance(line, dict) else {})
                item, variant = resolve_line(validated["item_id"], validated["variant_id"])
            except (ValidationError, PricingError):
                removed.append(line if isinstance(line, dict) else {})
                continue
            described.append(describe_line(item, variant, validated["quantity"]))

    method = body.get("shipping_method") or "standard"
    if method not in SHIPPING_METHODS:
        return jsonify({"message": "Choose standard or express delivery."}), 400
    result = price_lines(described, shipping_method=method, coupon_code=body.get("coupon_code"),
                         state=body.get("state"))
    result["removed"] = removed
    return jsonify(result), 200


@cart_bp.route("/<int:cart_item_id>", methods=["PUT"])
@jwt_required()
def update_cart_item(cart_item_id):
    user_id = int(get_jwt_identity())
    cart_item = CartItem.query.filter_by(id=cart_item_id, user_id=user_id).first()
    if not cart_item:
        return jsonify({"message": "Cart item not found."}), 404

    try:
        validated = UpdateCartItemSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    if validated["quantity"] > cart_item.available_stock:
        return jsonify({"message": f"Only {cart_item.available_stock} in stock."}), 400

    cart_item.quantity = validated["quantity"]
    db.session.commit()
    return jsonify(cart_item.to_dict()), 200


@cart_bp.route("/<int:cart_item_id>", methods=["DELETE"])
@jwt_required()
def remove_cart_item(cart_item_id):
    user_id = int(get_jwt_identity())
    cart_item = CartItem.query.filter_by(id=cart_item_id, user_id=user_id).first()
    if not cart_item:
        return jsonify({"message": "Cart item not found."}), 404

    db.session.delete(cart_item)
    db.session.commit()
    return jsonify({"message": "Removed from cart."}), 200


@cart_bp.route("/checkout", methods=["POST"])
@jwt_required()
def checkout():
    user_id = int(get_jwt_identity())
    cart_items = CartItem.query.filter_by(user_id=user_id).order_by(CartItem.id).all()

    if not cart_items:
        return jsonify({"message": "Your cart is empty."}), 400

    # Receipts, payment and refund emails all go to this address, so it
    # must be one the customer has proved they own. Checked before
    # anything is reserved. `code` lets the page offer "Resend link".
    user = db.session.get(User, user_id)
    if current_app.config["REQUIRE_EMAIL_VERIFICATION"] and user.email_verified_at is None:
        return jsonify({
            "message": f"Please confirm your email address ({user.email}) before checking out. "
                       "Check your inbox for the link we sent.",
            "code": "email_unverified",
        }), 403
    # The demo viewer browses the admin area; it isn't a shopper.
    if user.role == "demo":
        return jsonify({"message": "The demo admin account can't place orders. Sign in as a customer instead.",
                        "code": "demo_read_only"}), 403

    # Free up stock held by other customers' abandoned orders first, so
    # it counts as available for this checkout.
    release_expired_holds()

    # Where the order goes and how. Validated (and the phone normalised)
    # BEFORE anything is written, so a bad address never reserves stock.
    data = request.get_json(silent=True) or {}
    try:
        delivery = DeliverySchema().load(data.get("delivery") or {})
    except ValidationError as err:
        return jsonify({"message": "Please check your delivery details.", "errors": err.messages}), 400
    shipping_method = data.get("shipping_method") or "standard"
    if shipping_method not in SHIPPING_METHODS:
        return jsonify({"message": "Choose standard or express delivery."}), 400
    coupon_code = data.get("coupon_code") if isinstance(data.get("coupon_code"), str) else None

    line_items = [(ci.item_id, ci.quantity, ci.variant_id) for ci in cart_items]

    try:
        order_id, purchases = fulfill_purchase(user_id, line_items, delivery,
                                               shipping_method=shipping_method, coupon_code=coupon_code)
    except PurchaseError as e:
        db.session.rollback()
        return jsonify({"message": e.message, "code": e.code}), e.status_code

    # The order is created AWAITING PAYMENT: amount fixed from server-side
    # prices, stock held for PAYMENT_HOLD_MINUTES (see services/payments.py).
    order = Order.query.filter_by(order_id=order_id).one()
    prepare_order_for_payment(order, purchases)

    # The cart is emptied in the same transaction as the order, so a
    # failed checkout never leaves the cart partially emptied.
    for ci in cart_items:
        db.session.delete(ci)

    db.session.commit()

    # Ask the gateway for a checkout page only AFTER committing: a slow
    # network call must never hold the database transaction open. If the
    # gateway can't be reached, the order still exists, and its page
    # offers "Pay now" until the hold runs out.
    try:
        authorization_url = start_payment(order, user.email)
    except PaymentError as e:
        return jsonify({"message": e.message, "order_id": order_id}), e.status_code

    return jsonify({
        "message": "Order created. Complete your payment to confirm it.",
        "order_id": order_id,
        "authorization_url": authorization_url,
        "amount": order.amount_naira,
        "purchases": [p.to_dict() for p in purchases],
    }), 201
