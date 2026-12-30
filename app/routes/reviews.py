from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from marshmallow import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.item import Item
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.review import Review
from app.models.review_like import ReviewLike
from app.models.user import User
from app.schemas import ReviewSchema

reviews_bp = Blueprint("reviews", __name__)

# Keys the frontend's sort dropdown sends. Centralized here (not
# scattered as string literals) so the route and any future caller
# agree on exactly what's valid — anything else silently falls back
# to "recent" rather than erroring, since a bad/stale sort value
# shouldn't break the page.
SORT_OPTIONS = {
    "recent": Review.created_at.desc(),
    "rating_desc": Review.rating.desc(),
    "rating_asc": Review.rating.asc(),
}


def _has_purchased(user_id, item_id):
    # A PAID, non-cancelled purchase. An order that's merely awaiting
    # payment (or expired unpaid) doesn't earn the right to review.
    return (
        Purchase.query
        .join(Order, Order.order_id == Purchase.order_id)
        .filter(Purchase.user_id == user_id, Purchase.item_id == item_id,
                Purchase.status != "cancelled", Order.payment_status == "paid")
        .first()
        is not None
    )


def _attach_like_data(reviews, user_id):
    """Bulk-computes like_count and liked_by_me for a page of reviews
    in exactly 2 queries total, not 2-per-review. Mirrors how
    get_reviews already computes rating_avg/review_count with one
    grouped query instead of iterating."""
    review_ids = [r.id for r in reviews]
    if not review_ids:
        return [], []

    like_counts = dict(
        db.session.query(ReviewLike.review_id, func.count(ReviewLike.id))
        .filter(ReviewLike.review_id.in_(review_ids))
        .group_by(ReviewLike.review_id)
        .all()
    )

    liked_ids = set()
    if user_id is not None:
        liked_ids = {
            row.review_id for row in
            ReviewLike.query.filter(
                ReviewLike.review_id.in_(review_ids),
                ReviewLike.user_id == user_id,
            ).all()
        }

    return like_counts, liked_ids


@reviews_bp.route("/items/<int:item_id>/reviews", methods=["GET"])
@jwt_required(optional=True)   # public: visitors read reviews; signed-in users also see their own likes
def get_reviews(item_id):
    item = Item.get_active(item_id)  # archived items take no new reviews and show none
    if not item:
        return jsonify({"message": "Item not found."}), 404

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 10, type=int), 1), 50)
    sort = request.args.get("sort", "recent")
    order_clause = SORT_OPTIONS.get(sort, SORT_OPTIONS["recent"])

    # created_at.desc() as a secondary key even on rating sorts, so
    # reviews with a tied rating still come out newest-first instead
    # of in arbitrary DB order — matters most for rating_desc/asc where
    # ties are common (lots of 5-star reviews on a popular item).
    query = (
        Review.query
        .filter_by(item_id=item_id)
        .order_by(order_clause, Review.created_at.desc())
    )
    total = query.count()
    reviews = query.offset((page - 1) * per_page).limit(per_page).all()

    avg, count = (
        db.session.query(func.avg(Review.rating), func.count(Review.id))
        .filter(Review.item_id == item_id)
        .first()
    )

    identity = get_jwt_identity()
    user_id = int(identity) if identity is not None else None
    like_counts, liked_ids = _attach_like_data(reviews, user_id)

    return jsonify({
        "reviews": [
            r.to_dict(like_count=like_counts.get(r.id, 0), liked_by_me=r.id in liked_ids)
            for r in reviews
        ],
        # float(): PostgreSQL returns AVG() as Decimal (see items.py).
        "rating_avg": round(float(avg), 1) if avg is not None else None,
        "review_count": count or 0,
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": (total + per_page - 1) // per_page if total else 0,
        "sort": sort if sort in SORT_OPTIONS else "recent",
    }), 200


@reviews_bp.route("/items/<int:item_id>/reviews", methods=["POST"])
@jwt_required()
def create_review(item_id):
    user_id = int(get_jwt_identity())
    item = Item.get_active(item_id)  # archived items take no new reviews and show none
    if not item:
        return jsonify({"message": "Item not found."}), 404

    # Only customers who actually bought this item can review it —
    # keeps the section from filling up with drive-by ratings from
    # people who've never touched the product.
    if not _has_purchased(user_id, item_id):
        return jsonify({"message": "You can only review items you've purchased."}), 403

    if Review.query.filter_by(user_id=user_id, item_id=item_id).first():
        return jsonify({"message": "You've already reviewed this item. Edit your existing review instead."}), 409

    data = request.get_json(silent=True) or {}
    try:
        validated = ReviewSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    review = Review(
        user_id=user_id,
        item_id=item_id,
        rating=validated["rating"],
        comment=validated.get("comment") or None,
    )
    db.session.add(review)
    db.session.commit()

    return jsonify({"message": "Review posted.", "review": review.to_dict()}), 201


@reviews_bp.route("/reviews/<int:review_id>", methods=["PUT"])
@jwt_required()
def update_review(review_id):
    user_id = int(get_jwt_identity())
    review = db.session.get(Review, review_id)
    if not review:
        return jsonify({"message": "Review not found."}), 404
    if review.user_id != user_id:
        return jsonify({"message": "You can only edit your own review."}), 403

    data = request.get_json(silent=True) or {}
    try:
        validated = ReviewSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    review.rating = validated["rating"]
    review.comment = validated.get("comment") or None
    db.session.commit()

    return jsonify({"message": "Review updated.", "review": review.to_dict()}), 200


@reviews_bp.route("/reviews/<int:review_id>", methods=["DELETE"])
@jwt_required()
def delete_review(review_id):
    user_id = int(get_jwt_identity())
    review = db.session.get(Review, review_id)
    if not review:
        return jsonify({"message": "Review not found."}), 404

    # Owners remove their own review; admins moderate anyone's (e.g.
    # abusive content) rather than editing someone else's opinion.
    user = db.session.get(User, user_id)
    if review.user_id != user_id and (not user or user.role != "admin"):
        return jsonify({"message": "You can't delete this review."}), 403

    db.session.delete(review)  # cascades to ReviewLike rows via the relationship
    db.session.commit()
    return jsonify({"message": "Review deleted."}), 200


@reviews_bp.route("/reviews/<int:review_id>/like", methods=["POST"])
@jwt_required()
def like_review(review_id):
    user_id = int(get_jwt_identity())
    review = db.session.get(Review, review_id)
    if not review:
        return jsonify({"message": "Review not found."}), 404

    if not ReviewLike.query.filter_by(review_id=review_id, user_id=user_id).first():
        db.session.add(ReviewLike(review_id=review_id, user_id=user_id))
        try:
            db.session.commit()
        except IntegrityError:
            # Same double-click race as add-to-cart/add-to-wishlist:
            # the unique constraint catches it, the other request's
            # insert already won, nothing left for us to do.
            db.session.rollback()

    like_count = ReviewLike.query.filter_by(review_id=review_id).count()
    return jsonify({"message": "Liked.", "like_count": like_count, "liked_by_me": True}), 200


@reviews_bp.route("/reviews/<int:review_id>/like", methods=["DELETE"])
@jwt_required()
def unlike_review(review_id):
    user_id = int(get_jwt_identity())
    review = db.session.get(Review, review_id)
    if not review:
        return jsonify({"message": "Review not found."}), 404

    like = ReviewLike.query.filter_by(review_id=review_id, user_id=user_id).first()
    if like:
        db.session.delete(like)
        db.session.commit()

    like_count = ReviewLike.query.filter_by(review_id=review_id).count()
    return jsonify({"message": "Unliked.", "like_count": like_count, "liked_by_me": False}), 200