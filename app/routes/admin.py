"""Admin API: catalogue management (products, images, options,
categories, brands). Orders, customers, inventory, promo codes, settings
and reports live in the sibling admin_*.py modules; they all register
routes on the one `admin_bp` blueprint defined here.

Every route that changes something uses @role_required("admin"). Routes
that only read use @admin_view_required, which also lets the read-only
demo viewer in (with customer details masked).
"""
from urllib.parse import urlparse

from flask import Blueprint, g, jsonify, request
from marshmallow import ValidationError
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.brand import Brand
from app.models.cart_item import CartItem
from app.models.category import Category
from app.models.item import Item
from app.models.item_image import ItemImage
from app.models.item_variant import ItemVariant
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.review import Review
from app.models.wishlist_item import WishlistItem
from app.schemas import BrandSchema, CategorySchema, ItemSchema, VariantSchema
from app.services import inventory, storage
from app.services.catalog import serialize_items, unique_slug
from app.services.payments import release_expired_holds
from app.services.settings import get_settings
from app.utils.decorators import admin_view_required, role_required
from app.utils.time import utcnow
from app.utils.uploads import UploadError, delete_uploaded_file, save_uploaded_image

admin_bp = Blueprint("admin", __name__)

MAX_IMAGES_PER_ITEM = 8


def _invalid(err):
    return jsonify({"message": "Please check the highlighted fields.", "errors": err.messages}), 400


def _check_references(validated):
    """A category or brand id that doesn't exist would otherwise surface
    as a database error (500) on commit."""
    if validated.get("category_id") is not None and db.session.get(Category, validated["category_id"]) is None:
        return jsonify({"message": "Invalid input.", "errors": {"category_id": ["Category not found."]}}), 400
    if validated.get("brand_id") is not None and db.session.get(Brand, validated["brand_id"]) is None:
        return jsonify({"message": "Invalid input.", "errors": {"brand_id": ["Brand not found."]}}), 400
    return None


# ------------------------------------------------------------
# PRODUCTS
# ------------------------------------------------------------
@admin_bp.route("/items", methods=["GET"])
@admin_view_required
def list_items():
    """Paginated product list for the admin table, including archived
    products on request. Query: q, category_id, brand_id,
    state (active | archived | low | out | sale), page, per_page."""
    release_expired_holds()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 20, type=int), 1), 100)
    state = request.args.get("state", "active")
    threshold = get_settings()["low_stock_threshold"]

    query = Item.query
    if state == "archived":
        query = query.filter(Item.is_active.is_(False))
    else:
        query = query.filter(Item.is_active.is_(True))
        if state == "low":
            query = query.filter(Item.stock > 0, Item.stock <= threshold)
        elif state == "out":
            query = query.filter(Item.stock == 0)
        elif state == "sale":
            query = query.filter(Item.compare_at_price.isnot(None), Item.compare_at_price > Item.price)
    if request.args.get("category_id", type=int):
        query = query.filter(Item.category_id == request.args.get("category_id", type=int))
    if request.args.get("brand_id", type=int):
        query = query.filter(Item.brand_id == request.args.get("brand_id", type=int))
    text = (request.args.get("q") or "").strip().lower()
    if text:
        like = f"%{text}%"
        query = query.filter(or_(func.lower(Item.name).like(like), func.lower(func.coalesce(Item.sku, "")).like(like)))

    total = query.count()
    items = query.order_by(Item.created_at.desc(), Item.id.desc()).offset((page - 1) * per_page).limit(per_page).all()
    return jsonify({
        "items": serialize_items(items),
        "page": page, "per_page": per_page, "total": total,
        "total_pages": (total + per_page - 1) // per_page if total else 0,
        "low_stock_threshold": threshold,
    }), 200


@admin_bp.route("/items/<int:item_id>", methods=["GET"])
@admin_view_required
def get_item_admin(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    data = item.to_dict(include_images=True)
    data["uploads_available"] = storage.uploads_available()
    return jsonify(data), 200


def _apply_item_fields(item, validated):
    for field in ("name", "description", "details", "price", "category_id", "brand_id", "sku",
                  "compare_at_price", "is_featured"):
        if field in validated:
            setattr(item, field, validated[field])
    if "specs" in validated:
        item.specs = validated["specs"]


@admin_bp.route("/items", methods=["POST"])
@role_required("admin")
def create_item():
    try:
        validated = ItemSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    bad = _check_references(validated)
    if bad:
        return bad

    item = Item(stock=validated.get("stock", 0), slug=unique_slug(Item, validated["name"]))
    _apply_item_fields(item, validated)
    db.session.add(item)
    db.session.flush()
    inventory.record_initial_stock(item.id, None, item.stock, actor_user_id=g.current_user.id)
    db.session.commit()

    # The item exists now, so the client's next move is to send images
    # and options to their own endpoints.
    return jsonify({"message": "Item created.", "item": item.to_dict(include_images=True)}), 201


@admin_bp.route("/items/<int:item_id>", methods=["PUT"])
@role_required("admin")
def update_item(item_id):
    item = Item.get_active(item_id)  # archived items are read-only history
    if not item:
        return jsonify({"message": "Item not found."}), 404

    try:
        validated = ItemSchema(partial=True).load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    bad = _check_references(validated)
    if bad:
        return bad

    # With partial data the schema can only compare the two prices when
    # both were sent; check the result against what's stored too.
    new_price = validated.get("price", item.price)
    new_compare = validated.get("compare_at_price", item.compare_at_price)
    if "compare_at_price" in validated and new_compare is not None and new_compare <= new_price:
        return jsonify({"message": "Invalid input.", "errors": {
            "compare_at_price": ["The original price must be higher than the selling price."]}}), 400

    _apply_item_fields(item, validated)
    if "price" in validated and item.compare_at_price is not None and item.compare_at_price <= item.price:
        item.compare_at_price = None   # no longer a discount

    # Typing a new stock figure into the product form is a correction;
    # it goes through the ledger like every other stock change. Products
    # with options take their stock from the options instead.
    if "stock" in validated and not item.active_variants and validated["stock"] != item.stock:
        try:
            inventory.adjust_stock(item.id, None, validated["stock"] - item.stock,
                                   reason="correction", actor_user_id=g.current_user.id)
        except inventory.StockError as err:
            db.session.rollback()
            return jsonify({"message": err.message}), err.status_code

    db.session.commit()
    db.session.refresh(item)
    return jsonify({"message": "Item updated.", "item": item.to_dict(include_images=True)}), 200


@admin_bp.route("/items/<int:item_id>", methods=["DELETE"])
@role_required("admin")
def delete_item(item_id):
    item = db.session.get(Item, item_id)
    if not item or not item.is_active:
        return jsonify({"message": "Item not found."}), 404

    # Carts and wishlists are "I might buy this" state, not history, so
    # they're cleared whether the item ends up archived or deleted.
    CartItem.query.filter_by(item_id=item_id).delete()
    WishlistItem.query.filter_by(item_id=item_id).delete()

    has_history = Purchase.query.filter_by(item_id=item_id).first() is not None

    if has_history:
        # ARCHIVE: purchases (order history, revenue) and the reviews
        # they made possible keep pointing at a real row. Images are
        # kept too, because receipts still show them.
        item.is_active = False
        item.archived_at = utcnow()
        db.session.commit()
        return jsonify({"message": "Item archived. It has order history, so it was hidden from the shop instead of deleted."}), 200

    # HARD DELETE: nothing historical points here. Reviews are deleted
    # one at a time through the session so each one's likes go with it
    # via the ORM cascade (a bulk .delete() would skip that).
    for review in Review.query.filter_by(item_id=item_id).all():
        db.session.delete(review)
    from app.models.stock_movement import StockMovement
    StockMovement.query.filter_by(item_id=item_id).delete()

    # Record the file paths BEFORE the delete: the cascade removes the
    # ItemImage rows along with the item.
    image_urls = [image.image_url for image in item.images]
    db.session.delete(item)
    db.session.commit()

    # Storage cleanup only AFTER the commit succeeded.
    for url in image_urls:
        delete_uploaded_file(url)

    return jsonify({"message": "Item deleted."}), 200


@admin_bp.route("/items/<int:item_id>/restore", methods=["POST"])
@role_required("admin")
def restore_item(item_id):
    item = db.session.get(Item, item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    if item.is_active:
        return jsonify({"message": "This product is already on sale."}), 409
    item.is_active, item.archived_at = True, None
    db.session.commit()
    return jsonify({"message": "Product restored to the shop.", "item": item.to_dict(include_images=True)}), 200


# ------------------------------------------------------------
# PRODUCT IMAGES
# ------------------------------------------------------------
def _room_for_images(item, adding):
    if len(item.images) + adding > MAX_IMAGES_PER_ITEM:
        return jsonify({"message": f"A product can have at most {MAX_IMAGES_PER_ITEM} images."}), 400
    return None


@admin_bp.route("/items/<int:item_id>/images", methods=["POST"])
@role_required("admin")
def add_item_images(item_id):
    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404

    files = request.files.getlist("images")
    if not files:
        return jsonify({"message": "No image files provided."}), 400
    full = _room_for_images(item, len(files))
    if full:
        return full

    # Appending, not replacing: new images go after whatever's already
    # there, so the existing cover image stays the cover.
    next_order = max((img.display_order for img in item.images), default=-1) + 1
    saved = []
    try:
        for i, file_storage in enumerate(files):
            url = save_uploaded_image(file_storage)
            image = ItemImage(item_id=item.id, image_url=url, display_order=next_order + i)
            db.session.add(image)
            saved.append(image)
    except UploadError as err:
        # Partial-batch failure: everything saved in this call is undone
        # together, so a bad 4th file of 5 doesn't leave 3 orphans behind.
        db.session.rollback()
        for image in saved:
            delete_uploaded_file(image.image_url)
        return jsonify({"message": err.message}), err.status_code

    db.session.commit()
    return jsonify({"message": "Images added.", "item": item.to_dict(include_images=True)}), 201


@admin_bp.route("/items/<int:item_id>/images/url", methods=["POST"])
@role_required("admin")
def add_item_image_url(item_id):
    """Attach an image that is already hosted somewhere (a CDN, the
    manufacturer's press kit). Works on every deployment, including ones
    without upload storage."""
    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    url = str((request.get_json(silent=True) or {}).get("url") or "").strip()
    parsed = urlparse(url)
    local = url.startswith("/static/") and ".." not in url
    if not local and (parsed.scheme != "https" or not parsed.netloc or len(url) > 500):
        return jsonify({"message": "Enter a full https:// image address."}), 400
    full = _room_for_images(item, 1)
    if full:
        return full
    next_order = max((img.display_order for img in item.images), default=-1) + 1
    db.session.add(ItemImage(item_id=item.id, image_url=url, display_order=next_order))
    db.session.commit()
    return jsonify({"message": "Image added.", "item": item.to_dict(include_images=True)}), 201


@admin_bp.route("/items/<int:item_id>/images/order", methods=["PATCH"])
@role_required("admin")
def reorder_item_images(item_id):
    """Sets the gallery order; the first id becomes the cover image."""
    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    ids = (request.get_json(silent=True) or {}).get("image_ids")
    current = {img.id: img for img in item.images}
    if not isinstance(ids, list) or sorted(ids) != sorted(current):
        return jsonify({"message": "Send every image id of this product exactly once."}), 400
    for position, image_id in enumerate(ids):
        current[image_id].display_order = position
    db.session.commit()
    db.session.refresh(item)
    return jsonify({"message": "Image order saved.", "item": item.to_dict(include_images=True)}), 200


@admin_bp.route("/items/<int:item_id>/images/<int:image_id>", methods=["DELETE"])
@role_required("admin")
def delete_item_image(item_id, image_id):
    image = ItemImage.query.filter_by(id=image_id, item_id=item_id).first()
    if not image:
        return jsonify({"message": "Image not found."}), 404

    image_url = image.image_url
    db.session.delete(image)
    db.session.commit()
    # File removed only after the row is gone for good.
    delete_uploaded_file(image_url)

    return jsonify({"message": "Image deleted."}), 200


# ------------------------------------------------------------
# PRODUCT OPTIONS (variants)
# ------------------------------------------------------------
@admin_bp.route("/items/<int:item_id>/variants", methods=["PUT"])
@role_required("admin")
def save_variants(item_id):
    """Replaces the product's list of options with the one sent.

    Rows with an id are updated, rows without are created, and existing
    options left out are retired (kept for order history, hidden from
    the shop). An empty list turns the product back into a simple one.
    """
    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    payload = (request.get_json(silent=True) or {}).get("variants")
    if not isinstance(payload, list) or len(payload) > 30:
        return jsonify({"message": "Send a list of up to 30 options."}), 400
    try:
        rows = VariantSchema(many=True).load(payload)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
    names = [row["name"].strip().lower() for row in rows]
    if len(set(names)) != len(names):
        return jsonify({"message": "Each option needs a different name."}), 400

    existing = {v.id: v for v in item.variants}
    kept = set()
    had_options = bool(item.active_variants)
    actor = g.current_user.id
    for position, row in enumerate(rows):
        variant = existing.get(row["id"]) if row["id"] else None
        if row["id"] and variant is None:
            return jsonify({"message": "One of the options doesn't belong to this product."}), 400
        if variant is None:
            variant = ItemVariant(item_id=item.id, name=row["name"].strip(), stock=row["stock"])
            db.session.add(variant)
            db.session.flush()
            inventory.record_initial_stock(item.id, variant.id, variant.stock, actor_user_id=actor)
        else:
            delta = row["stock"] - variant.stock
            variant.name, variant.is_active = row["name"].strip(), True
            if delta:
                variant.stock = row["stock"]
                db.session.flush()
                inventory.record_initial_stock(item.id, variant.id, delta, actor_user_id=actor, reason="correction")
        variant.sku, variant.price, variant.sort_order = row["sku"], row["price"], position
        kept.add(variant.id)

    for variant in existing.values():
        if variant.id not in kept and variant.is_active:
            variant.is_active = False
            # A cart can't hold an option that no longer exists.
            CartItem.query.filter_by(variant_id=variant.id).delete()

    db.session.flush()
    if rows:
        if not had_options:
            # The product's own stock figure is replaced by its options'.
            CartItem.query.filter_by(item_id=item.id, variant_id=None).delete()
        inventory.sync_item_stock(item.id)
    elif had_options:
        inventory.sync_item_stock(item.id)   # no options left: stock restarts from 0
    db.session.commit()
    db.session.refresh(item)
    return jsonify({"message": "Options saved.", "item": item.to_dict(include_images=True)}), 200


# ------------------------------------------------------------
# CATEGORIES AND BRANDS
# ------------------------------------------------------------
def _taxonomy_routes(model, schema_cls, label, plural):
    """Create / rename / delete are identical for categories and brands,
    so both sets of routes are built from this one definition."""
    fk = Item.category_id if model is Category else Item.brand_id

    def create():
        try:
            validated = schema_cls().load(request.get_json(silent=True) or {})
        except ValidationError as err:
            return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
        name = validated["name"].strip()
        if not name:
            return jsonify({"message": "Invalid input.", "errors": {"name": [f"{label} name is required."]}}), 400
        if model.query.filter(func.lower(model.name) == name.lower()).first():
            return jsonify({"message": f"That {label.lower()} already exists."}), 409
        row = model(name=name, slug=unique_slug(model, name), description=validated.get("description"))
        db.session.add(row)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"message": f"That {label.lower()} already exists."}), 409
        return jsonify({"message": f"{label} created.", label.lower(): row.to_dict()}), 201

    def update(row_id):
        row = db.session.get(model, row_id)
        if row is None:
            return jsonify({"message": f"{label} not found."}), 404
        try:
            validated = schema_cls().load(request.get_json(silent=True) or {})
        except ValidationError as err:
            return jsonify({"message": "Invalid input.", "errors": err.messages}), 400
        name = validated["name"].strip()
        clash = model.query.filter(func.lower(model.name) == name.lower(), model.id != row.id).first()
        if not name or clash:
            return jsonify({"message": f"Another {label.lower()} already has that name."}), 409
        if name != row.name:
            row.name, row.slug = name, unique_slug(model, name, exclude_id=row.id)
        row.description = validated.get("description")
        db.session.commit()
        return jsonify({"message": f"{label} updated.", label.lower(): row.to_dict()}), 200

    def delete(row_id):
        row = db.session.get(model, row_id)
        if row is None:
            return jsonify({"message": f"{label} not found."}), 404
        in_use = db.session.query(func.count(Item.id)).filter(fk == row.id).scalar()
        if in_use:
            return jsonify({"message": f"{in_use} product(s) still use this {label.lower()}. "
                                       "Move them first, then delete it."}), 409
        db.session.delete(row)
        db.session.commit()
        return jsonify({"message": f"{label} deleted."}), 200

    admin_bp.add_url_rule(f"/{plural}", f"create_{label.lower()}", role_required("admin")(create), methods=["POST"])
    admin_bp.add_url_rule(f"/{plural}/<int:row_id>", f"update_{label.lower()}", role_required("admin")(update), methods=["PUT"])
    admin_bp.add_url_rule(f"/{plural}/<int:row_id>", f"delete_{label.lower()}", role_required("admin")(delete), methods=["DELETE"])


_taxonomy_routes(Category, CategorySchema, "Category", "categories")
_taxonomy_routes(Brand, BrandSchema, "Brand", "brands")


# ------------------------------------------------------------
# HEADLINE NUMBERS
# ------------------------------------------------------------
@admin_bp.route("/stats", methods=["GET"])
@admin_view_required
def get_stats():
    release_expired_holds()
    # Catalogue numbers count only items currently for sale. Sales
    # figures below deliberately do NOT filter on that: sales of a
    # since-archived item still happened.
    total_items = Item.query.filter_by(is_active=True).count()
    total_stock = (
        db.session.query(func.coalesce(func.sum(Item.stock), 0))
        .filter(Item.is_active.is_(True))
        .scalar()
    )
    # Money actually received and kept: PAID orders that weren't
    # cancelled. Unpaid (awaiting/expired) orders never brought money in;
    # cancelled ones were refunded. Revenue is what customers paid for
    # goods: line totals less any promo discount (delivery fees are
    # reported separately in the analytics).
    counted = (Purchase.status != "cancelled", Order.payment_status == "paid")
    paid_lines = lambda q: q.join(Order, Order.order_id == Purchase.order_id).filter(*counted)
    gross = paid_lines(
        db.session.query(func.coalesce(func.sum(Purchase.price_at_purchase * Purchase.quantity), 0))
    ).scalar()
    discounts = (db.session.query(func.coalesce(func.sum(Order.discount_kobo), 0))
                 .filter(Order.payment_status == "paid", Order.status != "cancelled").scalar()) // 100
    total_units_sold = paid_lines(db.session.query(func.coalesce(func.sum(Purchase.quantity), 0))).scalar()
    total_transactions = paid_lines(Purchase.query).count()

    return jsonify({
        "total_items": total_items,
        "total_stock": total_stock,
        "total_revenue": gross - discounts,
        "total_units_sold": total_units_sold,
        "total_transactions": total_transactions,
    }), 200


@admin_bp.route("/low-stock", methods=["GET"])
@admin_view_required
def get_low_stock():
    """Active products at or below the low-stock threshold, most urgent
    (0 left) first."""
    release_expired_holds()
    items = (
        Item.query
        .filter(Item.is_active.is_(True))  # archived items can't be restocked, so they're never "low"
        .filter(Item.stock <= get_settings()["low_stock_threshold"])
        .order_by(Item.stock.asc(), Item.name)
        .all()
    )
    return jsonify(serialize_items(items)), 200


# The rest of the admin API registers on admin_bp too.
from app.routes import admin_orders, admin_store, admin_insights  # noqa: E402,F401
