from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.item import Item
from app.models.wishlist_item import WishlistItem

wishlist_bp = Blueprint("wishlist", __name__)


@wishlist_bp.route("", methods=["GET"])
@jwt_required()
def get_wishlist():
    user_id = int(get_jwt_identity())
    wishlist_items = WishlistItem.query.filter_by(user_id=user_id).all()
    return jsonify([wi.to_dict() for wi in wishlist_items]), 200


# Keyed by item_id, not by a wishlist-row id — unlike cart (which needs
# a specific row for quantity updates), wishlist is a pure on/off toggle.
# The frontend only ever knows the item's id, so that's simpler for
# both sides than making it look up a wishlist entry id first.
@wishlist_bp.route("/<int:item_id>", methods=["POST"])
@jwt_required()
def add_to_wishlist(item_id):
    user_id = int(get_jwt_identity())

    item = Item.get_active(item_id)
    if not item:
        return jsonify({"message": "Item not found."}), 404

    existing = WishlistItem.query.filter_by(user_id=user_id, item_id=item_id).first()
    if existing:
        return jsonify({"message": "Already on your wishlist.", "wishlist_item": existing.to_dict()}), 200

    entry = WishlistItem(user_id=user_id, item_id=item_id)
    db.session.add(entry)
    try:
        db.session.commit()
    except IntegrityError:
        # Same double-click race as add-to-cart: the unique constraint
        # catches it, so we just return what the other request wrote.
        db.session.rollback()
        existing = WishlistItem.query.filter_by(user_id=user_id, item_id=item_id).first()
        return jsonify({"message": "Already on your wishlist.", "wishlist_item": existing.to_dict()}), 200

    return jsonify({"message": "Added to wishlist.", "wishlist_item": entry.to_dict()}), 201


@wishlist_bp.route("/<int:item_id>", methods=["DELETE"])
@jwt_required()
def remove_from_wishlist(item_id):
    user_id = int(get_jwt_identity())
    entry = WishlistItem.query.filter_by(user_id=user_id, item_id=item_id).first()
    if not entry:
        return jsonify({"message": "Not on your wishlist."}), 404

    db.session.delete(entry)
    db.session.commit()
    return jsonify({"message": "Removed from wishlist."}), 200