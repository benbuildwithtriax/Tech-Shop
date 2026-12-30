from functools import wraps

from flask import g, jsonify
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.user import User

# Roles allowed to LOOK at the admin area. 'demo' is the read-only
# viewer used by the public demonstration.
ADMIN_VIEW_ROLES = ("admin", "demo")


def role_required(required_role):
    """Allows only users whose role is `required_role`. Used on every
    admin route that CHANGES something, so the demo viewer is refused.

    The role is read from the database on every request, never from the
    token, so a demoted admin loses access immediately.
    """
    def decorator(fn):
        @wraps(fn)
        @jwt_required()  # first: must have a valid session at all
        def wrapper(*args, **kwargs):
            user = db.session.get(User, int(get_jwt_identity()))
            if user is not None and user.role == "demo" and required_role == "admin":
                return jsonify({
                    "message": "This is a read-only demo of the admin area, so changes are turned off.",
                    "code": "demo_read_only",
                }), 403
            if not user or user.role != required_role:
                # 403 = "I know who you are, you're just not allowed"
                # (different from 401 = "I don't know who you are")
                return jsonify({"message": "Admins only."}), 403
            g.current_user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def admin_view_required(fn):
    """For admin routes that only READ. Admins see everything; the demo
    viewer gets the same pages with customer details masked (routes call
    mask_pii() on anything personal)."""
    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        user = db.session.get(User, int(get_jwt_identity()))
        if not user or user.is_deleted or user.role not in ADMIN_VIEW_ROLES:
            return jsonify({"message": "Admins only."}), 403
        g.current_user = user
        g.mask_pii = user.role == "demo"
        return fn(*args, **kwargs)
    return wrapper


def viewer_is_demo():
    return bool(g.get("mask_pii"))


def mask_email(email):
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    return f"{local[:1]}{'•' * 4}@{domain}"


def mask_text(value, keep=0):
    """Hides a personal value from the demo viewer, optionally keeping
    the first `keep` characters so rows are still tell-apart-able."""
    if not value:
        return value
    return f"{value[:keep]}{'•' * 6}"


def mask_delivery(delivery):
    """A delivery block with everything that identifies a person or a
    home hidden; city and state stay (they're what reports group by)."""
    if not delivery:
        return delivery
    return {
        **delivery,
        "recipient_name": mask_text(delivery.get("recipient_name"), 1),
        "phone": mask_text(delivery.get("phone"), 4),
        "address_line1": "Hidden in the demo",
        "address_line2": None,
        "notes": None,
    }
