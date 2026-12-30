from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    jwt_required, get_jwt_identity, create_access_token, create_refresh_token,
    set_access_cookies, set_refresh_cookies, unset_jwt_cookies,
)
from marshmallow import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.user import User
from app.models.purchase import Purchase
from app.models.review import Review
from app.models.wishlist_item import WishlistItem
from app.models.cart_item import CartItem
from app.utils.time import utcnow
from app.services.verification import send_verification_email
from app.utils.uploads import save_uploaded_image, delete_uploaded_file, UploadError
from app.schemas import (
    UpdateDisplayNameSchema, ChangeEmailSchema, ChangePasswordSchema, DeleteAccountSchema,
)

profile_bp = Blueprint("profile", __name__)


# ------------------------------------------------------------
# These routes ask for the CURRENT password, so without a limit they're
# a password-guessing oracle for anyone holding a session (a stolen
# cookie, or an unlocked shared computer): guess until "Current password
# is incorrect" stops appearing. 5 FAILED checks per minute per IP; a
# correct password never counts against it (deduct_when).
# ------------------------------------------------------------
def _failed_password_check(response):
    return response.status_code == 401


password_check_limit = limiter.limit("5 per minute", deduct_when=_failed_password_check)


def _current_user():
    """Every route below needs this same lookup — @jwt_required() only
    proves the request carries a valid token for user id X, not that
    user X still exists (and now, not that they haven't since deleted
    their account). Centralizing it means that check happens exactly
    once per request instead of six slightly-different copies."""
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user or user.is_deleted:
        return None
    return user


@profile_bp.route("/profile", methods=["GET"])
@jwt_required()
def get_profile():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    order_ids = {
        p.order_id or f"single-{p.id}"
        for p in Purchase.query.filter_by(user_id=user.id).all()
    }
    wishlist_count = WishlistItem.query.filter_by(user_id=user.id).count()
    review_count = Review.query.filter_by(user_id=user.id).count()

    data = user.to_dict()
    data.update({
        "order_count": len(order_ids),
        "wishlist_count": wishlist_count,
        "review_count": review_count,
    })
    return jsonify(data), 200


@profile_bp.route("/profile/display-name", methods=["PATCH"])
@jwt_required()
def update_display_name():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        validated = UpdateDisplayNameSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    # Already whitespace-trimmed by the schema's pre_load hook, so
    # what we validated is exactly what we store.
    user.display_name = validated["display_name"]
    db.session.commit()

    return jsonify({"message": "Display name updated.", "user": user.to_dict()}), 200


@profile_bp.route("/profile/email", methods=["PATCH"])
@password_check_limit
@jwt_required()
def change_email():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        validated = ChangeEmailSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    new_email = validated["new_email"]

    if not user.check_password(validated["current_password"]):
        return jsonify({"message": "Current password is incorrect."}), 401

    if new_email == user.email:
        return jsonify({"message": "That's already your current email."}), 400

    if User.query.filter_by(email=new_email).first():
        return jsonify({"message": "That email is already in use."}), 409

    user.email = new_email
    # A new address is unproven: checkout waits until the customer
    # clicks the link sent to it (old links were for the old address
    # and stop working; see EmailVerificationToken.email).
    user.email_verified_at = None
    try:
        db.session.commit()
    except IntegrityError:
        # Someone registered (or switched to) this address between the
        # check above and this commit. The unique index caught it.
        db.session.rollback()
        return jsonify({"message": "That email is already in use."}), 409
    send_verification_email(user)

    # No token refresh needed — the JWT only encodes user.id, never the
    # email, so every existing session (this device and any other) stays
    # valid exactly as-is. Nothing to explain to the frontend here.
    return jsonify({"message": f"Email updated. We've sent a link to {new_email} to confirm it.",
                    "user": user.to_dict()}), 200


@profile_bp.route("/profile/password", methods=["PATCH"])
@password_check_limit
@jwt_required()
def change_password():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        validated = ChangePasswordSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    if not user.check_password(validated["current_password"]):
        return jsonify({"message": "Current password is incorrect."}), 401

    if validated["new_password"] != validated["confirm_password"]:
        return jsonify({"message": "New password and confirmation don't match."}), 400

    if user.check_password(validated["new_password"]):
        return jsonify({"message": "New password must be different from your current password."}), 400

    user.set_password(validated["new_password"])
    # Same mechanism as the forgot/reset-password flow: bumping this
    # invalidates every access/refresh token issued before this moment,
    # everywhere. Correct behavior if this change was prompted by a
    # compromised account — every OTHER session gets logged out.
    user.token_version += 1
    db.session.commit()

    # ...but re-issue a fresh pair for THIS session immediately after,
    # so the person who just proved they know the new password isn't
    # logged out of the tab they're sitting in. Every other device
    # still needs to log in again with the new password.
    access_token = create_access_token(
        identity=str(user.id), additional_claims={"token_version": user.token_version},
    )
    refresh_token = create_refresh_token(
        identity=str(user.id), additional_claims={"token_version": user.token_version},
    )
    response = jsonify({"message": "Password updated. You've been kept signed in on this device; other devices will need to log in again."})
    set_access_cookies(response, access_token)
    set_refresh_cookies(response, refresh_token)
    return response, 200


@profile_bp.route("/profile/avatar", methods=["POST"])
@jwt_required()
def upload_avatar():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    try:
        filename = save_uploaded_image(request.files.get("image"))
    except UploadError as err:
        return jsonify({"message": err.message}), err.status_code

    # Replacing an existing avatar — delete the old file AFTER the new
    # one is safely saved, not before. If save_uploaded_image had failed
    # above, we'd have returned already and the old avatar is untouched;
    # this ordering means a failed upload never leaves someone with no
    # avatar file on disk at all.
    old_filename = user.avatar_filename
    user.avatar_filename = filename
    db.session.commit()
    delete_uploaded_file(old_filename)

    return jsonify({"message": "Avatar updated.", "avatar_url": user.avatar_url()}), 200


@profile_bp.route("/profile/avatar", methods=["DELETE"])
@jwt_required()
def remove_avatar():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    if not user.avatar_filename:
        return jsonify({"message": "No avatar to remove."}), 400

    old_filename = user.avatar_filename
    user.avatar_filename = None
    db.session.commit()
    delete_uploaded_file(old_filename)  # after the commit, same rule as upload_avatar()

    return jsonify({"message": "Avatar removed."}), 200


@profile_bp.route("/profile", methods=["DELETE"])
@password_check_limit
@jwt_required()
def delete_account():
    user = _current_user()
    if not user:
        return jsonify({"message": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    try:
        validated = DeleteAccountSchema().load(data)
    except ValidationError as err:
        return jsonify({"message": "Invalid input.", "errors": err.messages}), 400

    if not user.check_password(validated["current_password"]):
        return jsonify({"message": "Current password is incorrect."}), 401

    # Soft delete — Purchase rows reference this user and are financial/
    # order history (admin revenue stats, dispute resolution), so we
    # never hard-delete the row itself. Instead: scramble the email so
    # it frees up for reuse, wipe the avatar file, mark deleted, and
    # bump token_version to kill every active session immediately.
    # Cart and wishlist aren't historical records, so those get hard-
    # deleted as part of the same transaction. Reviews are left as-is —
    # they're public content attached to items, not account data, same
    # reasoning as why deleting a review is a moderation action (see
    # routes/reviews.py) rather than something account deletion cascades.
    old_avatar = user.avatar_filename  # file removed after the commit below

    CartItem.query.filter_by(user_id=user.id).delete()
    WishlistItem.query.filter_by(user_id=user.id).delete()

    user.email = f"deleted-user-{user.id}@deleted.invalid"
    user.display_name = None
    user.avatar_filename = None
    user.is_deleted = True
    user.deleted_at = utcnow()
    user.token_version += 1
    # Password hash is left alone (not cleared) — an unreachable email
    # plus is_deleted blocking login at /auth/login means it's already
    # unusable for auth; there's no scenario where zeroing it out adds
    # protection, and keeping it avoids leaving password_hash nullable
    # or nullable-checked everywhere it's currently assumed to be set.

    db.session.commit()
    delete_uploaded_file(old_avatar)

    response = jsonify({"message": "Account deleted."})
    unset_jwt_cookies(response)
    return response, 200