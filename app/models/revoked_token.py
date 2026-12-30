from app.extensions import db
from app.utils.time import utcnow


class RevokedToken(db.Model):
    """A JWT that was explicitly ended (logout) before its natural expiry.

    JWTs are self-contained: once issued, they stay valid until they
    expire, no matter what the server thinks. Logging out by deleting
    the browser's cookies doesn't help if someone already copied the
    token, because the refresh token alone would keep minting new
    sessions for up to 30 days. Recording the token's unique id (jti)
    here lets the blocklist check in app/__init__.py reject it on every
    later request.

    token_version (on User) is the "log out EVERYWHERE" switch; this
    table is the "log out THIS session" one.
    """
    __tablename__ = "revoked_tokens"

    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(36), unique=True, nullable=False, index=True)
    token_type = db.Column(db.String(10), nullable=False)  # "access" or "refresh"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # When the token would have expired anyway. After that, the JWT
    # library rejects it on its own, so the row is just dead weight and
    # gets pruned (see prune_expired).
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    revoked_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    @classmethod
    def prune_expired(cls):
        """Deletes rows whose token has expired naturally. Called on
        logout, so the table stays roughly "sessions ended in the last 30
        days" instead of growing forever, with no scheduled job needed."""
        cls.query.filter(cls.expires_at < utcnow()).delete(synchronize_session=False)
