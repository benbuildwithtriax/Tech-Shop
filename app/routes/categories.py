from flask import Blueprint, jsonify

from app.models.brand import Brand
from app.models.category import Category

categories_bp = Blueprint("categories", __name__)
brands_bp = Blueprint("brands", __name__)


@categories_bp.route("", methods=["GET"])
def get_categories():
    categories = Category.query.order_by(Category.sort_order, Category.name).all()
    return jsonify([c.to_dict() for c in categories]), 200


@brands_bp.route("", methods=["GET"])
def get_brands():
    return jsonify([b.to_dict() for b in Brand.query.order_by(Brand.name).all()]), 200
