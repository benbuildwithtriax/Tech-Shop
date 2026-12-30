from app.extensions import db
from app.utils.time import utcnow, as_aware_utc

class Review(db.Model):
    __tablename__ = "reviews"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(1000), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", backref=db.backref("reviews", lazy=True))
    item = db.relationship("Item", backref=db.backref("reviews", lazy=True))
    # cascade="all, delete-orphan" — deleting a review (owner action or
    # admin moderation in routes/reviews.py) removes its likes with it
    # in the same transaction, so ReviewLike rows never outlive the
    # review they point at.
    likes = db.relationship("ReviewLike", backref="review", lazy=True, cascade="all, delete-orphan")

    # One review per person per item — a repeat customer edits their
    # existing review (PUT /reviews/<id>) instead of stacking a new
    # one. Same pattern as the (user_id, item_id) constraint on
    # CartItem: enforced at the DB level, not just checked in Python.
    __table_args__ = (
        db.UniqueConstraint("user_id", "item_id", name="uq_review_user_item"),
        db.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating_range"),
    )

    @staticmethod
    def _mask_email(email):
        # Unlike buyer_email in the admin orders view (admin-only),
        # reviews are shown to every visitor. Masking keeps the
        # reviewer recognizable-ish ("j***n@gmail.com") without
        # printing a full, scrapeable email address next to it.
        if not email or "@" not in email:
            return "Anonymous"
        local, domain = email.split("@", 1)
        masked_local = local[0] + "*" if len(local) <= 2 else local[0] + "*" * (len(local) - 2) + local[-1]
        return f"{masked_local}@{domain}"

    def to_dict(self, like_count=None, liked_by_me=None):
        # like_count/liked_by_me are optional because the caller has two
        # very different situations: listing 50 reviews at once (routes
        # bulk-computes both with two grouped queries to avoid a 50x
        # N+1) vs. returning the single review just created/edited/
        # unliked (falls back to len(self.likes), cheap for exactly one
        # row). Passing None here always means "figure it out yourself,"
        # never "there are zero."
        return {
            "id": self.id,
            "item_id": self.item_id,
            "user_id": self.user_id,
            # The name the reviewer chose to show, if they set one;
            # otherwise their email with the middle hidden.
            "reviewer": (self.user.display_name if self.user and self.user.display_name
                         else self._mask_email(self.user.email if self.user else None)),
            "rating": self.rating,
            "comment": self.comment,
            "created_at": as_aware_utc(self.created_at).isoformat(),
            "updated_at": as_aware_utc(self.updated_at).isoformat(),
            "like_count": len(self.likes) if like_count is None else like_count,
            "liked_by_me": bool(liked_by_me),
        }