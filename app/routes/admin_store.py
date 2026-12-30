"""Admin API: customers, inventory, promo codes, store settings and
newsletter subscribers."""
from flask import g, jsonify, request
from marshmallow import ValidationError
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.coupon import Coupon
from app.models.item import Item
from app.models.newsletter_subscriber import NewsletterSubscriber
from app.models.order import Order
from app.models.stock_movement import StockMovement
from app.models.user import User
from app.routes.admin import admin_bp
from app.schemas import AdjustStockSchema, CouponSchema
from app.services import inventory, storage
from app.services.orders import STATUS_LABELS
from app.services.payments import release_expired_holds
from app.services.settings import SettingsError, get_settings, update_settings
from app.utils.decorators import admin_view_required, mask_email, mask_text, role_required, viewer_is_demo
from app.utils.time import as_aware_utc


def _paging():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 20, type=int), 1), 100)
    return page, per_page


def _page_meta(page, per_page, total):
    return {"page": page, "per_page": per_page, "total": total,
            "total_pages": (total + per_page - 1) // per_page if total else 0}


# ------------------------------------------------------------
# CUSTOMERS
# ------------------------------------------------------------
def _spend_subquery():
    """Per customer: paid, non-cancelled orders and what they came to."""
    return (db.session.query(
                Order.user_id.label("user_id"),
                func.count(Order.id).label("orders"),
                func.coalesce(func.sum(Order.amount_kobo), 0).label("spent_kobo"),
                func.max(Order.created_at).label("last_order_at"))
            .filter(Order.payment_status == "paid", Order.status != "cancelled")
            .group_by(Order.user_id).subquery())


def _customer_row(user, orders, spent_kobo, last_order_at):
    demo = viewer_is_demo()
    return {
        "id": user.id,
        "name": mask_text(user.display_name_or_default(), 1) if demo else user.display_name_or_default(),
        "email": mask_email(user.email) if demo else user.email,
        "avatar_url": None if demo else user.avatar_url(),
        "email_verified": user.email_verified_at is not None,
        "joined_at": as_aware_utc(user.created_at).isoformat() if user.created_at else None,
        "orders": int(orders or 0),
        "total_spent": int(spent_kobo or 0) // 100,
        "last_order_at": as_aware_utc(last_order_at).isoformat() if last_order_at else None,
    }


@admin_bp.route("/customers", methods=["GET"])
@admin_view_required
def list_customers():
    """Customer directory. Query: q (name or email), sort
    (recent | spend | orders), page, per_page."""
    page, per_page = _paging()
    spend = _spend_subquery()
    query = (db.session.query(User, spend.c.orders, spend.c.spent_kobo, spend.c.last_order_at)
             .outerjoin(spend, spend.c.user_id == User.id)
             .filter(User.role == "customer", User.is_deleted.is_(False)))
    text = (request.args.get("q") or "").strip().lower()
    if text and not viewer_is_demo():
        like = f"%{text}%"
        query = query.filter(or_(func.lower(User.email).like(like),
                                 func.lower(func.coalesce(User.display_name, "")).like(like)))
    total = query.count()
    sort = request.args.get("sort", "recent")
    if sort == "spend":
        query = query.order_by(func.coalesce(spend.c.spent_kobo, 0).desc(), User.id.desc())
    elif sort == "orders":
        query = query.order_by(func.coalesce(spend.c.orders, 0).desc(), User.id.desc())
    else:
        query = query.order_by(User.created_at.desc(), User.id.desc())
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    return jsonify({"customers": [_customer_row(*row) for row in rows], **_page_meta(page, per_page, total)}), 200


@admin_bp.route("/customers/<int:user_id>", methods=["GET"])
@admin_view_required
def get_customer(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role != "customer" or user.is_deleted:
        return jsonify({"message": "Customer not found."}), 404
    spend = _spend_subquery()
    stats = db.session.query(spend.c.orders, spend.c.spent_kobo, spend.c.last_order_at) \
        .filter(spend.c.user_id == user.id).first() or (0, 0, None)
    orders = Order.query.filter_by(user_id=user.id).order_by(Order.created_at.desc(), Order.id.desc()).limit(50).all()
    last_address = next((o.delivery_dict() for o in orders if o.address_line1), None)
    demo = viewer_is_demo()
    return jsonify({
        **_customer_row(user, *stats),
        "last_delivery": None if demo or not last_address else last_address,
        "wishlist_count": len(user.wishlist_items),
        "review_count": len(user.reviews),
        "order_history": [{
            "order_id": o.order_id,
            "placed_at": o.placed_at_iso(),
            "total": o.amount_naira,
            "status": o.status,
            "status_label": STATUS_LABELS.get(o.status, o.status),
            "payment_status": o.payment_status,
            "refund_status": o.refund_status,
        } for o in orders],
    }), 200


# ------------------------------------------------------------
# INVENTORY
# ------------------------------------------------------------
@admin_bp.route("/inventory", methods=["GET"])
@admin_view_required
def list_inventory():
    """Stock levels, one row per product with its options nested.
    Query: q, state (all | low | out), page, per_page."""
    release_expired_holds()
    page, per_page = _paging()
    threshold = get_settings()["low_stock_threshold"]
    query = Item.query.filter(Item.is_active.is_(True))
    state = request.args.get("state", "all")
    if state == "low":
        query = query.filter(Item.stock > 0, Item.stock <= threshold)
    elif state == "out":
        query = query.filter(Item.stock == 0)
    text = (request.args.get("q") or "").strip().lower()
    if text:
        like = f"%{text}%"
        query = query.filter(or_(func.lower(Item.name).like(like), func.lower(func.coalesce(Item.sku, "")).like(like)))
    total = query.count()
    items = query.order_by(Item.stock.asc(), Item.name).offset((page - 1) * per_page).limit(per_page).all()
    active = Item.query.filter(Item.is_active.is_(True))
    return jsonify({
        "items": [{
            "id": i.id, "name": i.name, "sku": i.sku, "image_url": i.get_image_url(), "stock": i.stock,
            "price": i.price,
            "state": "out" if i.stock == 0 else "low" if i.stock <= threshold else "ok",
            "variants": [{"id": v.id, "name": v.name, "sku": v.sku, "stock": v.stock} for v in i.active_variants],
        } for i in items],
        "summary": {
            "products": active.count(),
            "units": db.session.query(func.coalesce(func.sum(Item.stock), 0)).filter(Item.is_active.is_(True)).scalar(),
            "stock_value": db.session.query(func.coalesce(func.sum(Item.stock * Item.price), 0))
                           .filter(Item.is_active.is_(True)).scalar(),
            "low": active.filter(Item.stock > 0, Item.stock <= threshold).count(),
            "out": active.filter(Item.stock == 0).count(),
        },
        "low_stock_threshold": threshold,
        **_page_meta(page, per_page, total),
    }), 200


@admin_bp.route("/inventory/adjust", methods=["POST"])
@role_required("admin")
def adjust_inventory():
    try:
        data = AdjustStockSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    try:
        new_level = inventory.adjust_stock(
            data["item_id"], data["variant_id"], data["delta"], reason=data["reason"],
            actor_user_id=g.current_user.id, note=(data["note"] or "").strip() or None)
    except inventory.StockError as err:
        db.session.rollback()
        return jsonify({"message": err.message}), err.status_code
    db.session.commit()
    item = db.session.get(Item, data["item_id"])
    return jsonify({"message": "Stock updated.", "stock": new_level, "item_stock": item.stock}), 200


@admin_bp.route("/inventory/movements", methods=["GET"])
@admin_view_required
def list_movements():
    """The stock ledger, newest first. Optional ?item_id=."""
    page, per_page = _paging()
    query = StockMovement.query
    if request.args.get("item_id", type=int):
        query = query.filter(StockMovement.item_id == request.args.get("item_id", type=int))
    total = query.count()
    rows = query.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()) \
        .offset((page - 1) * per_page).limit(per_page).all()
    movements = [m.to_dict() for m in rows]
    if viewer_is_demo():
        for m in movements:
            m["actor"] = "Staff" if m["actor"] else None
    return jsonify({"movements": movements, **_page_meta(page, per_page, total)}), 200


# ------------------------------------------------------------
# PROMO CODES
# ------------------------------------------------------------
@admin_bp.route("/coupons", methods=["GET"])
@admin_view_required
def list_coupons():
    return jsonify([c.to_dict() for c in Coupon.query.order_by(Coupon.created_at.desc(), Coupon.id.desc()).all()]), 200


def _coupon_fields(coupon, data):
    coupon.description = data.get("description")
    coupon.kind, coupon.value = data["kind"], data["value"]
    coupon.min_subtotal, coupon.max_uses = data.get("min_subtotal", 0), data.get("max_uses")
    coupon.expires_at, coupon.is_active = data.get("expires_at"), data.get("is_active", True)


@admin_bp.route("/coupons", methods=["POST"])
@role_required("admin")
def create_coupon():
    try:
        data = CouponSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    code = data["code"].upper()
    if Coupon.query.filter_by(code=code).first():
        return jsonify({"message": "A promo code with that name already exists."}), 409
    coupon = Coupon(code=code)
    _coupon_fields(coupon, data)
    db.session.add(coupon)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "A promo code with that name already exists."}), 409
    return jsonify({"message": "Promo code created.", "coupon": coupon.to_dict()}), 201


@admin_bp.route("/coupons/<int:coupon_id>", methods=["PUT"])
@role_required("admin")
def update_coupon(coupon_id):
    coupon = db.session.get(Coupon, coupon_id)
    if coupon is None:
        return jsonify({"message": "Promo code not found."}), 404
    try:
        data = CouponSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    if data["code"].upper() != coupon.code:
        return jsonify({"message": "A promo code's name can't be changed. Create a new one instead."}), 400
    _coupon_fields(coupon, data)
    db.session.commit()
    return jsonify({"message": "Promo code updated.", "coupon": coupon.to_dict()}), 200


@admin_bp.route("/coupons/<int:coupon_id>", methods=["DELETE"])
@role_required("admin")
def delete_coupon(coupon_id):
    coupon = db.session.get(Coupon, coupon_id)
    if coupon is None:
        return jsonify({"message": "Promo code not found."}), 404
    # Orders keep the code as text (Order.coupon_code), so deleting the
    # coupon never rewrites history.
    db.session.delete(coupon)
    db.session.commit()
    return jsonify({"message": "Promo code deleted."}), 200


# ------------------------------------------------------------
# STORE SETTINGS
# ------------------------------------------------------------
@admin_bp.route("/settings", methods=["GET"])
@admin_view_required
def read_settings():
    from flask import current_app
    return jsonify({
        "settings": get_settings(),
        # Read-only facts about this deployment, shown for reference.
        "environment": {
            "payment_provider": current_app.config["PAYMENT_PROVIDER"],
            "mail_backend": current_app.config["MAIL_BACKEND"],
            "storage_backend": current_app.config["STORAGE_BACKEND"],
            "uploads_available": storage.uploads_available(),
            "demo_mode": current_app.config["DEMO_MODE"],
            "email_verification_required": current_app.config["REQUIRE_EMAIL_VERIFICATION"],
        },
    }), 200


@admin_bp.route("/settings", methods=["PUT"])
@role_required("admin")
def write_settings():
    try:
        settings = update_settings(request.get_json(silent=True) or {})
    except SettingsError as err:
        return jsonify({"message": "Please check the highlighted fields.", "errors": err.errors}), 400
    return jsonify({"message": "Settings saved.", "settings": settings}), 200


# ------------------------------------------------------------
# NEWSLETTER
# ------------------------------------------------------------
@admin_bp.route("/subscribers", methods=["GET"])
@admin_view_required
def list_subscribers():
    page, per_page = _paging()
    query = NewsletterSubscriber.query
    total = query.count()
    rows = query.order_by(NewsletterSubscriber.created_at.desc(), NewsletterSubscriber.id.desc()) \
        .offset((page - 1) * per_page).limit(per_page).all()
    subscribers = [r.to_dict() for r in rows]
    if viewer_is_demo():
        for s in subscribers:
            s["email"] = mask_email(s["email"])
    return jsonify({"subscribers": subscribers, **_page_meta(page, per_page, total)}), 200
