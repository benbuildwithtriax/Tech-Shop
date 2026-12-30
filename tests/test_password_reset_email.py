import smtplib
from unittest.mock import patch, MagicMock

import pytest

from app.services.email import EmailError, send_email


def _outbox(app):
    """Password-reset emails only (signing up also sends a "confirm your
    email" message, which test_email_verification.py covers)."""
    return [m for m in app.extensions.get("email_outbox", []) if "Reset your" in m["subject"]]


def _register(client, email="alice@example.com"):
    client.post("/api/auth/register", json={"email": email, "password": "password123"})


class TestResetEmail:
    def test_registered_user_gets_one_email_with_working_link(self, client, app):
        _register(client)
        client.post("/api/auth/forgot-password", json={"email": "Alice@Example.com"})

        assert len(_outbox(app)) == 1
        mail = _outbox(app)[0]
        assert mail["to"] == "alice@example.com"  # normalized address

        # The link carries the token in the #fragment, and that token
        # actually resets the password.
        link = next(line for line in mail["body"].splitlines() if "reset-password#token=" in line)
        assert link.startswith(app.config["SITE_URL"])
        token = link.split("#token=", 1)[1]

        response = client.post("/api/auth/reset-password", json={"token": token, "new_password": "brand-new-pass"})
        assert response.status_code == 200
        assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "brand-new-pass"}).status_code == 200

    def test_unknown_email_sends_nothing(self, client, app):
        response = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        assert response.status_code == 200
        assert _outbox(app) == []

    def test_send_failure_looks_identical_to_success(self, client, app):
        # If a failure surfaced as an error, it would reveal that the
        # address has an account (unknown emails never try to send).
        _register(client)
        app.config["DEV_MODE"] = False  # compare the real production response
        with patch("app.routes.auth.send_email", side_effect=EmailError("SMTP down")):
            failed = client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

        assert failed.status_code == unknown.status_code == 200
        assert failed.json == unknown.json


class TestSmtpBackend:
    """The production path, with smtplib mocked so no real mail is sent."""

    def _smtp_app(self, app):
        app.config.update(
            MAIL_BACKEND="smtp", MAIL_SERVER="smtp.example.com", MAIL_PORT=587,
            MAIL_USE_TLS=True, MAIL_USERNAME="mailer", MAIL_PASSWORD="secret",
            MAIL_FROM="Shop <no-reply@example.com>",
        )

    def test_uses_tls_then_login_then_sends(self, app):
        self._smtp_app(app)
        server = MagicMock()
        with patch("app.services.email.smtplib.SMTP") as smtp_class:
            smtp_class.return_value.__enter__.return_value = server
            send_email("bob@example.com", "Hi", "Body")

        smtp_class.assert_called_once_with("smtp.example.com", 587, timeout=10)
        # Order matters: TLS must be up BEFORE credentials are sent.
        assert [c[0] for c in server.method_calls] == ["starttls", "login", "send_message"]
        sent = server.send_message.call_args.args[0]
        assert sent["To"] == "bob@example.com" and sent["From"] == "Shop <no-reply@example.com>"

    def test_smtp_failure_becomes_email_error(self, app):
        self._smtp_app(app)
        with patch("app.services.email.smtplib.SMTP", side_effect=smtplib.SMTPConnectError(421, "down")):
            with pytest.raises(EmailError):
                send_email("bob@example.com", "Hi", "Body")
