import pytest
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from tests.conftest import register_and_login

PASSWORD = "password123"


class TestEmailsAreCaseInsensitive:
    def test_register_stores_trimmed_lowercase(self, client):
        response = client.post("/api/auth/register", json={"email": "  Alice@Example.COM ", "password": PASSWORD})
        assert response.status_code == 201
        assert response.json["user"]["email"] == "alice@example.com"

    def test_login_ignores_case_and_spaces(self, client):
        client.post("/api/auth/register", json={"email": "alice@example.com", "password": PASSWORD})
        response = client.post("/api/auth/login", json={"email": " ALICE@example.com", "password": PASSWORD})
        assert response.status_code == 200

    def test_same_email_in_different_case_is_a_duplicate(self, client):
        # Regression: these used to become two separate accounts.
        client.post("/api/auth/register", json={"email": "alice@example.com", "password": PASSWORD})
        response = client.post("/api/auth/register", json={"email": "Alice@Example.com", "password": PASSWORD})
        assert response.status_code == 409

    def test_forgot_password_finds_account_regardless_of_case(self, client):
        client.post("/api/auth/register", json={"email": "alice@example.com", "password": PASSWORD})
        response = client.post("/api/auth/forgot-password", json={"email": "ALICE@EXAMPLE.COM"})
        # dev_reset_token only appears when an account was actually found
        # (DEV_MODE is on in the test app).
        assert "dev_reset_token" in response.json


class TestChangeEmail:
    def test_cannot_take_another_accounts_email_in_different_case(self, client, app):
        other = app.test_client()
        register_and_login(other, email="taken@example.com")
        register_and_login(client, email="me@example.com")

        response = client.patch("/api/profile/email", json={"new_email": "TAKEN@example.com", "current_password": PASSWORD})
        assert response.status_code == 409

    def test_own_email_in_different_case_is_not_a_change(self, client):
        register_and_login(client, email="me@example.com")
        response = client.patch("/api/profile/email", json={"new_email": "Me@Example.com", "current_password": PASSWORD})
        assert response.status_code == 400


class TestDatabaseBackstop:
    def test_unique_index_on_lower_email(self, app, db):
        # Bypasses the schemas entirely, to prove the database itself
        # refuses a case-only duplicate.
        first = User(email="bob@example.com")
        first.set_password(PASSWORD)
        db.session.add(first)
        db.session.commit()

        clash = User(email="BOB@example.com")
        clash.set_password(PASSWORD)
        db.session.add(clash)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
