from flask import Blueprint, jsonify, request
from marshmallow import ValidationError
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.newsletter_subscriber import NewsletterSubscriber
from app.schemas import NewsletterSchema

newsletter_bp = Blueprint("newsletter", __name__)


@newsletter_bp.route("", methods=["POST"])
@limiter.limit("5 per minute")
def subscribe():
    """Adds an address to the newsletter list. The response is the same
    whether or not the address was already on it, so the form can't be
    used to check who has subscribed."""
    try:
        data = NewsletterSchema().load(request.get_json(silent=True) or {})
    except ValidationError as err:
        return jsonify({"message": "Enter a valid email address.", "errors": err.messages}), 400
    if NewsletterSubscriber.query.filter_by(email=data["email"]).first() is None:
        db.session.add(NewsletterSubscriber(email=data["email"]))
        try:
            db.session.commit()
        except IntegrityError:   # two submits at once: already there
            db.session.rollback()
    return jsonify({"message": "You're on the list."}), 200
