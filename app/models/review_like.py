from app.extensions import db
from app.utils.time import utcnow


class ReviewLike(db.Model):
    __tablename__ = "review_likes"
    __table_args__ = (
        # Same shape as CartItem's (user_id, item_id) constraint and
        # WishlistItem's (user_id, item_id) constraint — one like per
        # person per review, enforced at the DB level so a double-click
        # can't create two rows no matter what the route code does.
        db.UniqueConstraint("user_id", "review_id", name="uq_review_like_user_review"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    review_id = db.Column(db.Integer, db.ForeignKey("reviews.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)