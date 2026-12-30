from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import (
    create_access_token, create_refresh_token, jwt_required, get_jwt_identity,
    set_access_cookies, set_refresh_cookies, unset_jwt_cookies, decode_token,
)
from marshmallow import ValidationError
from sqlalchemy.exc import IntegrityError
from app.utils.time import utcnow
from app.extensions import db
from app.models.password_reset_token import PasswordResetToken
from app.models.revoked_token import RevokedToken
from app.models.user import User
from app.extensions import limiter
from app.services.email import send_email, EmailError
from werkzeug.security import check_password_hash
from app.schemas import RegisterSchema, LoginSchema, ForgotPasswordSchema, ResetPasswordSchema, normalize_email
from app.services.verification import send_verification_email, verify_email_token
auth_bp = Blueprint("auth", __name__)


def _hash_reset_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ------------------------------------------------------------
# BRUTE-FORCE PROTECTION HELPERS
# ------------------------------------------------------------
def _only_failed_attempts(response):
    """deduct_when for Flask-Limiter: count a request against the limit
    only if it FAILED authentication (401). Successful logins never
    use up the allowance, so a legitimate user can't throttle themselves.
    Only guesses do."""
    return response.status_code == 401


def _login_email_key():
    """Rate-limit key for the per-ACCOUNT login limit: the normalized
    email being attempted. The per-IP limit alone is beaten by an
    attacker rotating through many IPs (botnets, proxies) against one
    account. This caps guesses per account no matter where they come from.
    Normalized the same way as the schema, so "Alice@X.com" and
    "alice@x.com" share one counter."""
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    return f"login:{normalize_email(email)}" if isinstance(email, str) else "login:<none>"


# A real hash of a random password, computed once on first use. Login
# runs check_password_hash against it when the email is UNKNOWN, so that
# path takes as long as a wrong password for a real account. Otherwise
# "no such user" returns much faster than "wrong password" (no hashing),
# and timing alone would reveal which emails have accounts.
# Cached per hash method, so the dummy always costs exactly what this
# app's real hashes cost (the test app uses a cheaper method).
_dummy_password_hashes = {}


def _burn_password_check(password):
    method = current_app.config["PASSWORD_HASH_METHOD"]
    if method not in _dummy_password_hashes:
        dummy = User(email="timing@invalid")
        dummy.set_password(secrets.token_urlsafe(16))  # same method/cost as real accounts
        _dummy_password_hashes[method] = dummy.password_hash
    check_password_hash(_dummy_password_hashes[method], password)

@auth_bp.route("/register", methods=["POST"])
@limiter.limit("5 per minute")
def register():
    data = request.get_json(silent=True) or {}

    try:
        validated = RegisterSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    email = validated["email"]  # already trimmed + lowercased by NormalizedEmail
    password = validated["password"]

    duplicate_response = (jsonify({"message": "An account with that email already exists."}), 409)

    if User.query.filter_by(email=email).first():
        return duplicate_response

    user = User(email=email, role="customer")
    user.set_password(password)

    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        # A double-clicked "Sign up" can send two requests that both pass
        # the check above before either commits. The unique index catches
        # the second one; this turns that into the same clean 409 instead
        # of a 500. Same pattern as add-to-cart.
        db.session.rollback()
        return duplicate_response

    # The "confirm your email" link. Sending never fails the signup: the
    # account exists either way, and the banner in the shop has a
    # "Resend link" button.
    token = send_verification_email(user)
    response = {"message": "Account created. Check your email to confirm your address.", "user": user.to_dict()}
    if current_app.config.get("DEV_MODE"):   # same local shortcut as forgot-password
        response["dev_verification_token"] = token
    return jsonify(response), 201

@auth_bp.route("/login", methods=["POST"])
@limiter.limit("5 per minute")  # per IP: every attempt counts
@limiter.limit("10 per hour", key_func=_login_email_key, deduct_when=_only_failed_attempts)  # per account: failures only
def login():
    data = request.get_json(silent=True) or {}

    try:
        validated = LoginSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    email = validated["email"]
    password = validated["password"]

    user = User.query.filter_by(email=email).first()

    # Same message for "no such user," "wrong password," AND "this
    # account was deleted" — a distinct message on the deleted case
    # would let someone probe which emails used to have an account,
    # the same account-enumeration risk the vague forgot-password
    # response already guards against.
    if not user or user.is_deleted:
        _burn_password_check(password)  # equalize timing with the wrong-password path
        return jsonify({"message": "Invalid email or password."}), 401
    if not user.check_password(password):
        return jsonify({"message": "Invalid email or password."}), 401

    # NOTE: role is deliberately NOT embedded in the token anymore.
    # The token now only proves identity (who the user is). Any route
    # that cares about *permissions* (e.g. admin-only routes) re-checks
    # the role fresh from the database in the admin_required decorator,
    # so a demoted admin loses access immediately instead of waiting
    # for their old token to expire.
    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"token_version": user.token_version},
    )
    refresh_token = create_refresh_token(
        identity=str(user.id),
        additional_claims={"token_version": user.token_version},
    )

    response = jsonify({"user": user.to_dict()})
    set_access_cookies(response, access_token)
    set_refresh_cookies(response, refresh_token)
    return response, 200

def _session_response(user, status=200):
    """Signs `user` in: sets the access and refresh cookies."""
    claims = {"token_version": user.token_version}
    response = jsonify({"user": user.to_dict()})
    set_access_cookies(response, create_access_token(identity=str(user.id), additional_claims=claims))
    set_refresh_cookies(response, create_refresh_token(identity=str(user.id), additional_claims=claims))
    return response, status


# ------------------------------------------------------------
# DEMO ADMIN (demonstration deployments only)
# Signs the visitor in as the read-only 'demo' viewer, so they can look
# around the admin area without any credential being published. That
# role can't change anything and sees customer details masked
# (utils/decorators.py). Refused unless DEMO_MODE is on.
# ------------------------------------------------------------
@auth_bp.route("/demo-admin", methods=["POST"])
@limiter.limit("10 per minute")
def demo_admin_login():
    if not current_app.config.get("DEMO_MODE"):
        return jsonify({"message": "Not found."}), 404
    viewer = User.query.filter_by(role="demo", is_deleted=False).order_by(User.id).first()
    if viewer is None:
        return jsonify({"message": "The demo viewer hasn't been set up on this deployment "
                                   "(run `flask seed-demo`)."}), 503
    return _session_response(viewer)


@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user or user.is_deleted:
        return jsonify({"message": "User not found."}), 404

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"token_version": user.token_version},
    )
    response = jsonify({"message": "Session refreshed."})
    set_access_cookies(response, access_token)
    return response, 200

def _revoke_cookie_token(cookie_name):
    """Records the token in `cookie_name` as revoked, if it's one of ours.

    decode_token() checks the SIGNATURE (and expiry) first, so only
    genuine tokens this server issued can be revoked. Nobody can stuff
    the table with made-up ids. Missing, expired, forged or
    already-revoked tokens are simply skipped: there's nothing to end.
    """
    raw = request.cookies.get(cookie_name)
    if not raw:
        return
    try:
        payload = decode_token(raw)
    except Exception:  # expired / bad signature / malformed: nothing to revoke
        return
    if RevokedToken.query.filter_by(jti=payload["jti"]).first():
        return
    db.session.add(RevokedToken(
        jti=payload["jti"],
        token_type=payload["type"],
        user_id=int(payload["sub"]),
        expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
    ))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Ends THIS session on the server, not just in the browser.

    Deliberately not @jwt_required: logout must still work with an
    expired access token, which is exactly the state authFetch() is in
    when it gives up and logs the user out. Both tokens of the session
    are revoked: the access token (dead immediately rather than in up to
    15 minutes) and, more importantly, the 30-day refresh token. Other
    devices stay logged in; "log out everywhere" is what bumping
    token_version does.
    """
    _revoke_cookie_token(current_app.config["JWT_ACCESS_COOKIE_NAME"])
    _revoke_cookie_token(current_app.config["JWT_REFRESH_COOKIE_NAME"])
    RevokedToken.prune_expired()
    db.session.commit()

    response = jsonify({"message": "Logged out."})
    unset_jwt_cookies(response)
    return response, 200


@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def me():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user or user.is_deleted:
        return jsonify({"message": "User not found."}), 404
    return jsonify(user.to_dict()), 200


# ------------------------------------------------------------
# FORGOT PASSWORD
#
# Deliberately vague response either way ("if that email exists...")
# regardless of whether the account is real. Without this, someone
# could feed in emails one at a time and learn which ones are registered.
#
# The reset token is deliberately not a JWT. It is a random one-time
# secret, stored in the database as a hash, with a short 15-minute
# expiry and a used_at timestamp so it cannot be replayed.
# ------------------------------------------------------------
@auth_bp.route("/forgot-password", methods=["POST"])
@limiter.limit("5 per minute")
def forgot_password():
    data = request.get_json(silent=True) or {}

    try:
        validated = ForgotPasswordSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    email = validated["email"]
    response = {"message": "If that email exists, a reset link has been sent."}

    reset_token = secrets.token_urlsafe(32)
    token_hash = _hash_reset_token(reset_token)
    expires_at = utcnow() + timedelta(minutes=15)

    user = User.query.filter_by(email=email).first()

    if not user or user.is_deleted:
        db.session.execute(db.select(PasswordResetToken).limit(1))
        return jsonify(response), 200

    PasswordResetToken.query.filter_by(user_id=user.id, used_at=None).update({
    "used_at": utcnow()
})

    token_record = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.session.add(token_record)
    db.session.commit()

    # The token goes in the URL FRAGMENT (#token=...), not the query
    # string: browsers never send the fragment to any server, so the
    # token can't end up in web-server access logs or Referer headers.
    # reset-password.js reads it from window.location.hash.
    reset_link = f"{current_app.config['SITE_URL']}/reset-password#token={reset_token}"
    try:
        send_email(
            to=user.email,
            subject="Reset your Tech Shop password",
            body=(
                "Someone (hopefully you) asked to reset the password for this account.\n\n"
                f"Reset it here (the link expires in 15 minutes and works once):\n{reset_link}\n\n"
                "If you didn't ask for this, ignore this email; your password hasn't changed."
            ),
        )
    except EmailError:
        # Log it for whoever runs the server, but still give the user the
        # SAME response. An error here would tell an attacker "this email
        # has an account" (only real accounts reach this line), which
        # undoes the anti-enumeration design of this whole route.
        current_app.logger.error("password_reset_email_failed", exc_info=True, extra={"user_id": user.id})

    # Development shortcut: also return the raw token in the response, so
    # forgot-password.js can show the link on screen. Only behind
    # DEV_MODE, which validate_config() refuses in production. With it
    # on, the response differs for real vs. fake emails, which is
    # acceptable locally and never acceptable live.
    if current_app.config.get("DEV_MODE"):
        response["dev_reset_token"] = reset_token

    return jsonify(response), 200


@auth_bp.route("/reset-password", methods=["POST"])
# Tokens are 256-bit random, so guessing one is hopeless, but there's no
# reason to let anyone try thousands per second anyway.
@limiter.limit("10 per minute")
def reset_password():
    data = request.get_json(silent=True) or {}

    try:
        validated = ResetPasswordSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    token = validated["token"]
    new_password = validated["new_password"]

    token_record = PasswordResetToken.query.filter_by(
        token_hash=_hash_reset_token(token)
    ).first()

    if not token_record or not token_record.is_valid():
        return jsonify({"message": "Invalid or expired reset link."}), 400

    user = token_record.user
    user.set_password(new_password)
    user.token_version += 1  # invalidates every access token issued before this reset
    token_record.used_at = utcnow()
    db.session.commit()

    return jsonify({"message": "Password updated successfully."}), 200


# ------------------------------------------------------------
# EMAIL VERIFICATION (see services/verification.py)
# ------------------------------------------------------------
@auth_bp.route("/verify-email", methods=["POST"])
# No login needed: the link may be opened on another device (a phone's
# mail app). The 256-bit token is the proof; the limit just stops anyone
# trying thousands per second.
@limiter.limit("10 per minute")
def verify_email():
    token = (request.get_json(silent=True) or {}).get("token")
    if not isinstance(token, str) or not token:
        return jsonify({"message": "Verification token is required."}), 400
    user = verify_email_token(token)
    if user is None:
        return jsonify({"message": "This link is invalid or has expired. Log in and use \"Resend link\" to get a new one."}), 400
    return jsonify({"message": "Email confirmed. You're all set to check out.", "email": user.email}), 200


def _current_user_key():
    """Rate-limit key: the logged-in user, so one account can't flood an
    inbox by switching networks."""
    return f"resend-verification:{get_jwt_identity()}"


@auth_bp.route("/resend-verification", methods=["POST"])
@jwt_required()
@limiter.limit("3 per minute")
@limiter.limit("10 per day", key_func=_current_user_key)
def resend_verification():
    user = db.session.get(User, int(get_jwt_identity()))
    if user is None or user.is_deleted:
        return jsonify({"message": "User not found."}), 404
    if user.email_verified_at is not None:
        return jsonify({"message": "Your email is already confirmed."}), 409
    token = send_verification_email(user)
    response = {"message": f"We've sent a new link to {user.email}."}
    if current_app.config.get("DEV_MODE"):
        response["dev_verification_token"] = token
    return jsonify(response), 200
