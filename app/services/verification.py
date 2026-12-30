"""Email verification: proving a customer owns the address they signed
up with, before anything important (receipts, refund notices) is sent
there.

Flow:
  register / change email -> send_verification_email(user)
      -> email with  <site>/verify-email#token=...
  /verify-email page -> POST /api/auth/verify-email {token} -> verify_email_token()

Only CHECKOUT requires a verified address (see routes/cart.py); browsing,
the cart and the wishlist work straight away.
"""
import hashlib
import secrets
from datetime import timedelta

from flask import current_app

from app.extensions import db
from app.models.email_verification_token import EmailVerificationToken
from app.models.user import User
from app.services.email import EmailError, send_email
from app.utils.time import utcnow

TOKEN_LIFETIME = timedelta(hours=24)


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def send_verification_email(user):
    """Issues a fresh link (earlier unused ones stop working) and emails
    it. Returns the raw token (for DEV_MODE responses); never raises: an
    email failure is logged, and the user can press "Resend" later."""
    EmailVerificationToken.query.filter_by(user_id=user.id, used_at=None).update({"used_at": utcnow()})
    token = secrets.token_urlsafe(32)
    db.session.add(EmailVerificationToken(
        user_id=user.id, email=user.email, token_hash=_hash(token), expires_at=utcnow() + TOKEN_LIFETIME,
    ))
    db.session.commit()

    # In the URL FRAGMENT (#token=), like reset links: browsers never send
    # the fragment to a server, so it can't leak into access logs.
    link = f"{current_app.config['SITE_URL']}/verify-email#token={token}"
    try:
        send_email(
            to=user.email,
            subject="Confirm your email for Tech Shop",
            body=(
                f"Hi {user.display_name_or_default()},\n\n"
                "Please confirm this is your email address, so we can send your receipts "
                f"and order updates here:\n{link}\n\n"
                "The link works once and expires in 24 hours.\n\n"
                "If you didn't create a Tech Shop account, ignore this email.\n\n"
                "Tech Shop"
            ),
        )
    except EmailError:
        current_app.logger.error("verification_email_failed", exc_info=True, extra={"user_id": user.id})
    return token


def verify_email_token(token):
    """Marks the address verified. Returns the user, or None if the link
    is unknown, used, expired, or was sent to an address the account no
    longer has."""
    record = EmailVerificationToken.query.filter_by(token_hash=_hash(token)).first()
    if record is None or not record.is_valid():
        return None
    user = db.session.get(User, record.user_id)
    if user is None or user.is_deleted or user.email != record.email:
        return None
    record.used_at = utcnow()
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    db.session.commit()
    return user
