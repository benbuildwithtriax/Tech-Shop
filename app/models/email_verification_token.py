from app.extensions import db
from app.utils.time import utcnow, as_aware_utc


class EmailVerificationToken(db.Model):
    """A one-time "confirm your email" link (services/verification.py).

    Same design as PasswordResetToken: a random secret that's emailed to
    the user and stored here only as a SHA-256 hash, so a leaked
    database can't be used to verify anyone's address. `email` records
    WHICH address the link was sent to: if the user changes their email
    afterwards, an old link can't verify the new address.
    """
    __tablename__ = "email_verification_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    email = db.Column(db.String(255), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User", backref=db.backref("email_verification_tokens", lazy=True))

    def is_valid(self):
        return self.used_at is None and as_aware_utc(self.expires_at) > utcnow()
