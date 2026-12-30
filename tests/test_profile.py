import pytest
import io

from app.models.user import User
from tests.conftest import register_and_login, make_item, make_purchase, png_bytes


class TestGetProfile:
    def test_profile_returns_expected_fields(self, client):
        register_and_login(client, "profileview@example.com")
        response = client.get("/api/profile")
        assert response.status_code == 200
        body = response.json
        assert body["email"] == "profileview@example.com"
        assert body["display_name"] == "Profileview"  # derived from local part
        assert body["avatar_url"] is None
        assert body["order_count"] == 0
        assert body["wishlist_count"] == 0
        assert body["review_count"] == 0

    def test_profile_requires_auth(self, client):
        response = client.get("/api/profile")
        assert response.status_code == 401

    def test_profile_reflects_order_count(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "orders@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)

        response = client.get("/api/profile")
        assert response.json["order_count"] == 1


class TestUpdateDisplayName:
    def test_updates_successfully(self, client):
        register_and_login(client, "namechange@example.com")
        response = client.patch("/api/profile/display-name", json={"display_name": "Ben O."})
        assert response.status_code == 200
        assert response.json["user"]["display_name"] == "Ben O."

    def test_whitespace_is_trimmed(self, client):
        register_and_login(client, "trimname@example.com")
        response = client.patch("/api/profile/display-name", json={"display_name": "  Ben  "})
        assert response.status_code == 200
        assert response.json["user"]["display_name"] == "Ben"

    def test_empty_name_rejected(self, client):
        register_and_login(client, "emptyname@example.com")
        response = client.patch("/api/profile/display-name", json={"display_name": "   "})
        assert response.status_code == 400

    def test_overlong_name_rejected(self, client):
        register_and_login(client, "longname@example.com")
        response = client.patch("/api/profile/display-name", json={"display_name": "x" * 51})
        assert response.status_code == 400


class TestChangeEmail:
    def test_requires_correct_current_password(self, client):
        register_and_login(client, "emailowner@example.com", "password123")
        response = client.patch("/api/profile/email", json={
            "new_email": "new@example.com", "current_password": "wrongpass",
        })
        assert response.status_code == 401

    def test_rejects_duplicate_email(self, client):
        register_and_login(client, "existing@example.com")
        client.post("/api/auth/logout")
        register_and_login(client, "changer@example.com", "password123")

        response = client.patch("/api/profile/email", json={
            "new_email": "existing@example.com", "current_password": "password123",
        })
        assert response.status_code == 409

    def test_rejects_same_email(self, client):
        register_and_login(client, "same@example.com", "password123")
        response = client.patch("/api/profile/email", json={
            "new_email": "same@example.com", "current_password": "password123",
        })
        assert response.status_code == 400

    def test_successful_change_keeps_session_valid(self, client):
        register_and_login(client, "willchange@example.com", "password123")
        response = client.patch("/api/profile/email", json={
            "new_email": "changed@example.com", "current_password": "password123",
        })
        assert response.status_code == 200
        assert response.json["user"]["email"] == "changed@example.com"

        # Session cookie from before the change should still work —
        # the JWT never encoded the old email.
        me = client.get("/api/profile")
        assert me.status_code == 200
        assert me.json["email"] == "changed@example.com"


class TestChangePassword:
    def test_requires_correct_current_password(self, client):
        register_and_login(client, "pwowner@example.com", "password123")
        response = client.patch("/api/profile/password", json={
            "current_password": "wrongpass", "new_password": "newpassword1",
            "confirm_password": "newpassword1",
        })
        assert response.status_code == 401

    def test_rejects_mismatched_confirmation(self, client):
        register_and_login(client, "pwmismatch@example.com", "password123")
        response = client.patch("/api/profile/password", json={
            "current_password": "password123", "new_password": "newpassword1",
            "confirm_password": "somethingelse",
        })
        assert response.status_code == 400

    def test_rejects_identical_new_password(self, client):
        register_and_login(client, "pwsame@example.com", "password123")
        response = client.patch("/api/profile/password", json={
            "current_password": "password123", "new_password": "password123",
            "confirm_password": "password123",
        })
        assert response.status_code == 400

    def test_successful_change_keeps_current_session_but_revokes_others(self, client, app):
        email = "pwchange@example.com"
        login_a = register_and_login(client, email, "password123")

        # Simulate a second device holding an older token by capturing
        # its cookies, then acting through a fresh client instance.
        other_client = app.test_client()
        other_client.post("/api/auth/login", json={"email": email, "password": "password123"})
        assert other_client.get("/api/profile").status_code == 200

        response = client.patch("/api/profile/password", json={
            "current_password": "password123", "new_password": "newpassword1",
            "confirm_password": "newpassword1",
        })
        assert response.status_code == 200

        # Current session (client) stays logged in...
        assert client.get("/api/profile").status_code == 200
        # ...but the other device's token is now revoked.
        assert other_client.get("/api/profile").status_code == 401

        # New password actually works for a fresh login.
        relogin = client.post("/api/auth/login", json={"email": email, "password": "newpassword1"})
        assert relogin.status_code == 200


class TestAvatarUpload:
    def test_rejects_disallowed_extension(self, client):
        register_and_login(client, "avatarreject@example.com")
        response = client.post(
            "/api/profile/avatar",
            data={"image": (io.BytesIO(b"not an image"), "malware.exe")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 400

    def test_accepts_valid_image(self, client):
        register_and_login(client, "avataraccept@example.com")
        response = client.post(
            "/api/profile/avatar",
            data={"image": (png_bytes(), "avatar.png")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 200
        assert response.json["avatar_url"].startswith("/static/uploads/")

        profile = client.get("/api/profile")
        assert profile.json["avatar_url"] == response.json["avatar_url"]

    def test_remove_avatar(self, client):
        register_and_login(client, "avatarremove@example.com")
        client.post(
            "/api/profile/avatar",
            data={"image": (png_bytes(), "avatar.png")},
            content_type="multipart/form-data",
        )
        response = client.delete("/api/profile/avatar")
        assert response.status_code == 200
        assert client.get("/api/profile").json["avatar_url"] is None


class TestDeleteAccount:
    def test_requires_correct_password(self, client):
        register_and_login(client, "delwrongpw@example.com", "password123")
        response = client.delete("/api/profile", json={"current_password": "wrongpass"})
        assert response.status_code == 401

    def test_successful_deletion_blocks_future_login(self, client):
        email = "deleteme@example.com"
        register_and_login(client, email, "password123")
        response = client.delete("/api/profile", json={"current_password": "password123"})
        assert response.status_code == 200

        # Session is dead immediately...
        assert client.get("/api/profile").status_code == 401
        # ...and logging back in with the original credentials fails,
        # since the email itself was scrambled on deletion.
        relogin = client.post("/api/auth/login", json={"email": email, "password": "password123"})
        assert relogin.status_code == 401

    def test_purchase_history_survives_deletion(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "delkeepshistory@example.com", "password123")
        user_id = login_response.json["user"]["id"]
        make_purchase(app, user_id, item_id)

        client.delete("/api/profile", json={"current_password": "password123"})

        with app.app_context():
            from app.extensions import db
            from app.models.purchase import Purchase
            assert Purchase.query.filter_by(user_id=user_id).count() == 1
            user = db.session.get(User, user_id)
            assert user.is_deleted is True
            assert user.email != "delkeepshistory@example.com"

    def test_deleted_email_can_be_reused_for_new_registration(self, client):
        email = "reusable@example.com"
        register_and_login(client, email, "password123")
        client.delete("/api/profile", json={"current_password": "password123"})

        response = client.post("/api/auth/register", json={"email": email, "password": "password456"})
        assert response.status_code == 201

class TestDerivedDisplayName:
    """The name shown when a customer hasn't set one (welcome card,
    profile, admin) is derived from their email address."""

    @pytest.mark.parametrize("email, expected", [
        ("ada.obi@example.com", "Ada Obi"),
        ("chinedu_okafor@example.com", "Chinedu Okafor"),
        ("ngozi-eze@example.com", "Ngozi Eze"),
        ("ada.obi+shopping@gmail.com", "Ada Obi"),   # "+tag" is a mail filter label, not a name
        ("tunde@example.com", "Tunde"),
    ])
    def test_name_from_email(self, email, expected):
        from app.models.user import User
        assert User(email=email).display_name_or_default() == expected

    def test_chosen_display_name_wins(self):
        from app.models.user import User
        assert User(email="ada.obi@example.com", display_name="Mama Ada").display_name_or_default() == "Mama Ada"
