import re
from datetime import timedelta

import pytest

from app.config import ConfigError, validate_config
from app.extensions import db as _db
from app.models.email_verification_token import EmailVerificationToken
from app.models.user import User
from app.utils.time import utcnow
from tests.conftest import VALID_DELIVERY, make_item, register_and_login

# Every test here runs with verification REQUIRED (the production setting).
pytestmark = pytest.mark.app_config(REQUIRE_EMAIL_VERIFICATION=True)

EMAIL = "customer@example.com"


def _outbox(app):
    return app.extensions.get("email_outbox", [])


def _token_from_last_email(app, to=EMAIL):
    """The token from the most recent verification email to `to`, read
    the way a user would: from the link in the email body."""
    mail = [m for m in _outbox(app) if m["to"] == to and m["subject"].startswith("Confirm your email")][-1]
    return re.search(r"verify-email#token=([\w-]+)", mail["body"]).group(1)


def _verified(app, email=EMAIL):
    with app.app_context():
        return User.query.filter_by(email=email).one().email_verified_at is not None


def _checkout(client, app):
    client.post("/api/cart/add", json={"item_id": make_item(app), "quantity": 1})
    return client.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY})


class TestSignup:
    def test_signup_sends_link_and_starts_unverified(self, client, app):
        response = register_and_login(client)
        assert response.status_code == 200
        assert len(_outbox(app)) == 1
        mail = _outbox(app)[0]
        assert mail["to"] == EMAIL and "verify-email#token=" in mail["body"]
        assert client.get("/api/auth/me").json["email_verified"] is False

    def test_link_verifies_once(self, client, app):
        register_and_login(client)
        token = _token_from_last_email(app)
        response = client.post("/api/auth/verify-email", json={"token": token})
        assert response.status_code == 200
        assert client.get("/api/auth/me").json["email_verified"] is True
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400   # one use

    def test_link_works_without_being_logged_in(self, client, app):
        register_and_login(client)
        token = _token_from_last_email(app)
        other_device = app.test_client()
        assert other_device.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        assert _verified(app)

    @pytest.mark.parametrize("token", ["", "not-a-real-token", None, 123])
    def test_bad_tokens_rejected(self, client, app, token):
        register_and_login(client)
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400
        assert not _verified(app)

    def test_expired_link_rejected(self, client, app):
        register_and_login(client)
        token = _token_from_last_email(app)
        with app.app_context():
            EmailVerificationToken.query.update({EmailVerificationToken.expires_at: utcnow() - timedelta(minutes=1)})
            _db.session.commit()
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400

    def test_token_stored_only_as_hash(self, client, app):
        register_and_login(client)
        token = _token_from_last_email(app)
        with app.app_context():
            stored = EmailVerificationToken.query.one().token_hash
        assert token not in stored and len(stored) == 64


class TestResend:
    def test_resend_replaces_old_link(self, client, app):
        register_and_login(client)
        old = _token_from_last_email(app)
        assert client.post("/api/auth/resend-verification").status_code == 200
        new = _token_from_last_email(app)
        assert new != old
        assert client.post("/api/auth/verify-email", json={"token": old}).status_code == 400
        assert client.post("/api/auth/verify-email", json={"token": new}).status_code == 200

    def test_resend_refused_when_already_verified(self, client, app):
        register_and_login(client)
        client.post("/api/auth/verify-email", json={"token": _token_from_last_email(app)})
        assert client.post("/api/auth/resend-verification").status_code == 409

    def test_resend_requires_login(self, client):
        assert client.post("/api/auth/resend-verification").status_code == 401

    @pytest.mark.app_config(REQUIRE_EMAIL_VERIFICATION=True, RATELIMIT_ENABLED=True)
    def test_resend_is_rate_limited(self, client, app):
        register_and_login(client)
        codes = [client.post("/api/auth/resend-verification").status_code for _ in range(4)]
        assert codes[:3] == [200, 200, 200] and codes[3] == 429


class TestCheckoutNeedsVerifiedEmail:
    def test_unverified_customer_cannot_check_out(self, client, app):
        register_and_login(client)
        response = _checkout(client, app)
        assert response.status_code == 403
        assert response.json["code"] == "email_unverified"
        assert app.extensions["payment_gateway"].transactions == {}       # nothing reserved or charged
        assert len(client.get("/api/cart").json) == 1                   # cart untouched

    def test_verified_customer_can_check_out(self, client, app):
        register_and_login(client)
        client.post("/api/auth/verify-email", json={"token": _token_from_last_email(app)})
        assert _checkout(client, app).status_code == 201

    def test_cart_and_browsing_work_unverified(self, client, app):
        register_and_login(client)
        item_id = make_item(app)
        assert client.get("/api/items").status_code == 200
        assert client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1}).status_code in (200, 201)


class TestEmailChange:
    def _verified_customer(self, client, app):
        register_and_login(client)
        client.post("/api/auth/verify-email", json={"token": _token_from_last_email(app)})

    def test_new_address_must_be_verified(self, client, app):
        self._verified_customer(client, app)
        response = client.patch("/api/profile/email", json={"new_email": "new@example.com", "current_password": "password123"})
        assert response.status_code == 200
        assert response.json["user"]["email_verified"] is False
        assert _checkout(client, app).status_code == 403
        client.post("/api/auth/verify-email", json={"token": _token_from_last_email(app, to="new@example.com")})
        assert client.get("/api/auth/me").json["email_verified"] is True

    def test_link_for_old_address_cannot_verify_new_one(self, client, app):
        register_and_login(client)                                   # unverified, link sent to old address
        old_link = _token_from_last_email(app)
        client.patch("/api/profile/email", json={"new_email": "new@example.com", "current_password": "password123"})
        assert client.post("/api/auth/verify-email", json={"token": old_link}).status_code == 400
        assert not _verified(app, "new@example.com")


def test_production_refuses_verification_off(app):
    config = dict(app.config, APP_ENV="production", REQUIRE_EMAIL_VERIFICATION=False)
    with pytest.raises(ConfigError, match="REQUIRE_EMAIL_VERIFICATION"):
        validate_config(config)
