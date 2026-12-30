from flask import current_app
from app.extensions import db
from app.config import DEFAULT_PASSWORD_HASH_METHOD
from werkzeug.security import generate_password_hash, check_password_hash
from app.utils.time import utcnow, as_aware_utc

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)

    # Database-level backstop for case-insensitive uniqueness. The
    # schemas already lowercase every email (NormalizedEmail), but a
    # unique index on lower(email) means no code path, now or later, can
    # store "Alice@x.com" next to "alice@x.com", even one that skips the
    # schema. Same "enforce it in the DB, not only in Python" approach as
    # the cart/wishlist/review unique constraints.
    __table_args__ = (
        db.Index("uq_users_email_lower", db.func.lower(email), unique=True),
    )

    # We NEVER store the raw password — only a hash. If the DB is ever
    # leaked, the actual passwords stay unrecoverable (assuming a strong
    # hash algorithm, which werkzeug's generate_password_hash uses).
    password_hash = db.Column(db.String(255), nullable=False)

    # Optional — falls back to a name derived from the email's local part
    # (see to_dict) when not set, so existing accounts created before this
    # column existed don't show up blank.
    display_name = db.Column(db.String(50), nullable=True)

    # Just the filename (e.g. "a1b2c3....jpg"), same pattern as
    # Item.image_url below it — the route reconstructs the full
    # /static/uploads/ path. Nullable: no avatar means the frontend
    # shows its default person-outline icon.
    avatar_filename = db.Column(db.String(255), nullable=True)

    # 'customer', 'admin', or 'demo'. 'demo' is the read-only viewer used
    # by the public demonstration: it can open the admin pages but every
    # change is refused and customer details are masked (utils/decorators.py).
    role = db.Column(db.String(20), nullable=False, default="customer")
    # Incremented whenever every existing session for this user should
    # be invalidated immediately — currently just on password reset.
    # Every access token embeds the token_version that was current when
    # it was issued; the blocklist check in app/__init__.py rejects any
    # token whose embedded version doesn't match the CURRENT value here,
    # so bumping this number instantly logs out every existing session.
    token_version = db.Column(db.Integer, nullable=False, default=1)

    created_at = db.Column(db.DateTime, default=utcnow)

    # Soft delete — see delete_account() in routes/profile.py for why
    # this exists instead of an actual DELETE FROM users. is_deleted is
    # what login/token-blocklist checks gate on; deleted_at is just for
    # admin visibility/audit, nothing reads it to make a decision.
    is_deleted = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    deleted_at = db.Column(db.DateTime, nullable=True)

    # When the user proved they own `email` (clicked the link from
    # services/verification.py). NULL = not verified yet: they can browse
    # and fill a cart, but not check out. Cleared when the email changes.
    email_verified_at = db.Column(db.DateTime, nullable=True)

    # Relationship: lets us do user.purchases to get all their purchases,
    # without writing a manual JOIN query every time.
    purchases = db.relationship("Purchase", backref="user", lazy=True)

    def set_password(self, raw_password):
        # The method comes from config (PASSWORD_HASH_METHOD) instead of
        # being hardcoded, so the test suite can use a fast setting while
        # production keeps the deliberately slow one. See Config for the
        # default and why it's pbkdf2:sha256 rather than werkzeug's scrypt.
        # check_password() needs no matching change: the method and
        # iteration count are stored inside every hash, so hashes made
        # with any setting keep verifying correctly.
        method = current_app.config.get("PASSWORD_HASH_METHOD", DEFAULT_PASSWORD_HASH_METHOD)
        self.password_hash = generate_password_hash(raw_password, method=method)

    def check_password(self, raw_password):
        # Called at login — hashes the attempt and compares hashes,
        # never compares plain text to plain text
        return check_password_hash(self.password_hash, raw_password)

    def display_name_or_default(self):
        """What the frontend actually shows. A stored display_name always
        wins; otherwise we derive something readable from the email local
        part, same logic profile.js used to do client-side — moved server
        side now so every consumer (API, admin views, future email
        notifications) gets the same name without reimplementing it."""
        if self.display_name:
            return self.display_name
        # Drop any "+tag" first: Gmail and others deliver
        # ada.obi+shopping@gmail.com to ada.obi@gmail.com, and the tag is
        # a filing label, not part of the person's name. Without this the
        # welcome card would greet "Ada Obi+shopping".
        local = self.email.split("@")[0].split("+")[0]
        words = [w for w in local.replace(".", " ").replace("_", " ").replace("-", " ").split(" ") if w]
        return " ".join(w[:1].upper() + w[1:] for w in words) or self.email

    def avatar_url(self):
        if not self.avatar_filename:
            return None
        # Newer rows hold the full public URL (a /static/uploads/ path or
        # an object-storage address); older ones just the file name.
        if self.avatar_filename.startswith(("http", "/")):
            return self.avatar_filename
        return f"/static/uploads/{self.avatar_filename}"

    def to_dict(self):
        # What we're willing to expose over the API — notice password_hash
        # is never included here. This is the boundary between "internal
        # DB row" and "what the frontend is allowed to see."
        return {
            "id": self.id,
            "email": self.email,
            "display_name": self.display_name_or_default(),
            "avatar_url": self.avatar_url(),
            "role": self.role,
            "email_verified": self.email_verified_at is not None,
            "created_at": as_aware_utc(self.created_at).isoformat(),
        }