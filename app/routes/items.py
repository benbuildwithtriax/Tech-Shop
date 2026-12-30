"""Public catalogue API. No login: anyone can browse the shop."""
from flask import Blueprint, jsonify, request

from app.models.item import Item
from app.services import catalog
from app.services.payments import release_expired_holds

items_bp = Blueprint("items", __name__)
catalog_bp = Blueprint("catalog", __name__)


@items_bp.route("", methods=["GET"])
def get_items():
    """Every active product, as a flat list. Kept for simple clients; the
    storefront uses /api/catalog/products, which filters and paginates."""
    release_expired_holds()   # stock from abandoned unpaid orders goes back on sale first
    items = Item.query.filter_by(is_active=True).order_by(Item.id).all()
    return jsonify(catalog.serialize_items(items)), 200


@items_bp.route("/<int:item_id>", methods=["GET"])
def get_item(item_id):
    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404
    return jsonify(item.to_dict(include_images=True)), 200


@catalog_bp.route("/products", methods=["GET"])
def products():
    """Search, filter, sort and page through the catalogue.

    Query: q, category (slug), brand (slug, repeatable), min_price,
    max_price, in_stock=1, on_sale=1, rating (3|4), sort (featured |
    newest | price-asc | price-desc | rating | bestselling), page,
    per_page (max 48).
    """
    release_expired_holds()
    return jsonify(catalog.search_products(catalog.parse_filters(request.args))), 200


@catalog_bp.route("/suggest", methods=["GET"])
def suggest():
    """Type-ahead results for the search box."""
    return jsonify(catalog.suggest(request.args.get("q", ""))), 200


@catalog_bp.route("/products/by-ids", methods=["GET"])
def products_by_ids():
    """Card data for specific products, in the order asked for. Used by
    "recently viewed" and "compare", which keep ids in the browser."""
    try:
        ids = [int(x) for x in request.args.get("ids", "").split(",") if x.strip()][:12]
    except ValueError:
        return jsonify({"message": "ids must be a comma-separated list of numbers."}), 400
    found = {i.id: i for i in Item.query.filter(Item.id.in_(ids), Item.is_active.is_(True)).all()} if ids else {}
    ordered = [found[i] for i in ids if i in found]
    cards = catalog.serialize_items(ordered)
    if request.args.get("detail") == "1":   # compare needs the spec tables too
        for card, item in zip(cards, ordered):
            card["specs"] = item.specs
            card["variants"] = [v.to_dict() for v in item.active_variants]
    return jsonify(cards), 200
