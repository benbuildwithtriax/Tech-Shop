import io

from tests.conftest import register_and_login, make_admin, make_item, png_bytes


class TestRegister:
    def test_register_success(self, client):
        response = client.post("/api/auth/register", json={
            "email": "new@example.com", "password": "password123",
        })
        assert response.status_code == 201
        assert response.json["user"]["email"] == "new@example.com"
        # role should never be settable by the client — every new
        # account starts as a customer, admin only via promote_admin.py
        assert response.json["user"]["role"] == "customer"

    def test_register_duplicate_email_rejected(self, client):
        client.post("/api/auth/register", json={"email": "dupe@example.com", "password": "password123"})
        response = client.post("/api/auth/register", json={"email": "dupe@example.com", "password": "password123"})
        assert response.status_code == 409

    def test_register_short_password_rejected(self, client):
        response = client.post("/api/auth/register", json={"email": "x@example.com", "password": "short"})
        assert response.status_code == 400

    def test_register_invalid_email_rejected(self, client):
        response = client.post("/api/auth/register", json={"email": "not-an-email", "password": "password123"})
        assert response.status_code == 400


class TestLogin:
    def test_login_success_sets_cookies(self, client):
        client.post("/api/auth/register", json={"email": "a@example.com", "password": "password123"})
        response = client.post("/api/auth/login", json={"email": "a@example.com", "password": "password123"})
        assert response.status_code == 200
        # Simplest reliable check across werkzeug versions: the cookies
        # made it into the client's jar, proven by a subsequent
        # authenticated request succeeding without re-sending credentials.
        me_response = client.get("/api/auth/me")
        assert me_response.status_code == 200
        assert me_response.json["email"] == "a@example.com"

    def test_login_wrong_password_rejected(self, client):
        client.post("/api/auth/register", json={"email": "b@example.com", "password": "password123"})
        response = client.post("/api/auth/login", json={"email": "b@example.com", "password": "wrongpass"})
        assert response.status_code == 401

    def test_login_nonexistent_user_rejected(self, client):
        response = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "password123"})
        assert response.status_code == 401
        # Same message as wrong-password, on purpose — distinguishing
        # "no such user" from "wrong password" is an account-enumeration leak.
        assert "invalid" in response.json["message"].lower()


class TestMeAndLogout:
    def test_me_requires_auth(self, client):
        response = client.get("/api/auth/me")
        assert response.status_code == 401

    def test_logout_ends_session(self, client):
        register_and_login(client, "c@example.com")
        assert client.get("/api/auth/me").status_code == 200

        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401


class TestRefreshToken:
    def test_refresh_issues_new_access_token(self, client):
        register_and_login(client, "d@example.com")
        assert client.get("/api/auth/me").status_code == 200

        refresh_response = client.post("/api/auth/refresh")
        assert refresh_response.status_code == 200

        # The new access token should still work
        assert client.get("/api/auth/me").status_code == 200

    def test_refresh_without_refresh_cookie_rejected(self, client):
        # A client that never logged in has no refresh cookie at all
        response = client.post("/api/auth/refresh")
        assert response.status_code == 401

    def test_access_token_alone_cannot_hit_refresh_endpoint(self, client):
        # /auth/refresh requires the REFRESH token specifically —
        # an access-token-only request should be rejected, not silently
        # treated as if it were a refresh token. The refresh cookie is
        # scoped to path=/auth (JWT_REFRESH_COOKIE_PATH), so it must be
        # deleted with the matching path or this delete is a no-op and
        # the cookie stays put.
        register_and_login(client, "e@example.com")
        client.delete_cookie("ts_refresh", path="/api/auth")
        response = client.post("/api/auth/refresh")
        assert response.status_code == 401


class TestPasswordReset:
    def test_forgot_password_same_message_for_real_and_fake_email(self, client):
        client.post("/api/auth/register", json={"email": "real@example.com", "password": "password123"})
        real_response = client.post("/api/auth/forgot-password", json={"email": "real@example.com"})
        fake_response = client.post("/api/auth/forgot-password", json={"email": "nope@example.com"})
        assert real_response.status_code == fake_response.status_code == 200
        assert real_response.json["message"] == fake_response.json["message"]

    def test_reset_password_with_valid_token_updates_password(self, client):
        client.post("/api/auth/register", json={"email": "reset@example.com", "password": "oldpassword1"})
        forgot_response = client.post("/api/auth/forgot-password", json={"email": "reset@example.com"})
        token = forgot_response.json["dev_reset_token"]  # only present because DEV_MODE=True in the test fixture

        reset_response = client.post("/api/auth/reset-password", json={
            "token": token, "new_password": "newpassword1",
        })
        assert reset_response.status_code == 200

        # Old password should no longer work, new one should
        assert client.post("/api/auth/login", json={
            "email": "reset@example.com", "password": "oldpassword1",
        }).status_code == 401
        assert client.post("/api/auth/login", json={
            "email": "reset@example.com", "password": "newpassword1",
        }).status_code == 200

    def test_reset_password_invalidates_existing_session(self, client):
        # Log in first, capture that session, THEN reset the password —
        # the whole point of token_version is that the session from
        # before the reset should die immediately, not just at expiry.
        client.post("/api/auth/register", json={"email": "sess@example.com", "password": "oldpassword1"})
        client.post("/api/auth/login", json={"email": "sess@example.com", "password": "oldpassword1"})
        assert client.get("/api/auth/me").status_code == 200

        forgot_response = client.post("/api/auth/forgot-password", json={"email": "sess@example.com"})
        token = forgot_response.json["dev_reset_token"]
        client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})

        # The OLD session's cookies are still attached to this client,
        # but they should now be rejected — token_version moved on.
        assert client.get("/api/auth/me").status_code == 401

    def test_reset_password_token_is_single_use(self, client):
        client.post("/api/auth/register", json={"email": "once@example.com", "password": "oldpassword1"})
        forgot_response = client.post("/api/auth/forgot-password", json={"email": "once@example.com"})
        token = forgot_response.json["dev_reset_token"]

        first = client.post("/api/auth/reset-password", json={"token": token, "new_password": "newpassword1"})
        assert first.status_code == 200

        second = client.post("/api/auth/reset-password", json={"token": token, "new_password": "anotherpass1"})
        assert second.status_code == 400

    def test_reset_password_rejects_expired_or_garbage_token(self, client):
        response = client.post("/api/auth/reset-password", json={
            "token": "not-a-real-token", "new_password": "newpassword1",
        })
        assert response.status_code == 400


class TestRoleEnforcement:
    def test_customer_cannot_access_admin_routes(self, client):
        register_and_login(client, "cust@example.com")
        response = client.get("/api/admin/stats")
        assert response.status_code == 403

    def test_admin_can_access_admin_routes(self, client, app):
        email, password = make_admin(app)
        client.post("/api/auth/login", json={"email": email, "password": password})
        response = client.get("/api/admin/stats")
        assert response.status_code == 200

    def test_anonymous_cannot_access_admin_routes(self, client):
        response = client.get("/api/admin/stats")
        assert response.status_code == 401


class TestItemImages:
    def _login_admin(self, client, app):
        email, password = make_admin(app)
        client.post("/api/auth/login", json={"email": email, "password": password})

    def test_add_images_requires_admin(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "notadmin@example.com")
        response = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "photo.png")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 403

    def test_add_single_image(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)

        response = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "photo.png")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201
        assert len(response.json["item"]["images"]) == 1
        assert response.json["item"]["images"][0]["display_order"] == 0

    def test_add_multiple_images_preserves_order(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)

        response = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": [
                (png_bytes(), "first.png"),
                (png_bytes(), "second.png"),
                (png_bytes(), "third.png"),
            ]},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201
        images = response.json["item"]["images"]
        assert len(images) == 3
        assert [img["display_order"] for img in images] == [0, 1, 2]

    def test_second_upload_batch_appends_after_existing(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)

        client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "first.png")},
            content_type="multipart/form-data",
        )
        response = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "second.png")},
            content_type="multipart/form-data",
        )
        images = response.json["item"]["images"]
        assert len(images) == 2
        # Second batch's display_order picks up where the first left off —
        # the first upload's cover position (order 0) must survive.
        assert images[1]["display_order"] == 1

    def test_rejects_disallowed_extension(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)

        response = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (io.BytesIO(b"not an image"), "malware.exe")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 400
        # Failed upload shouldn't leave a partial gallery behind.
        item = client.get(f"/api/items/{item_id}").json
        assert item["images"] == []

    def test_delete_image(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)

        upload = client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "photo.png")},
            content_type="multipart/form-data",
        )
        image_id = upload.json["item"]["images"][0]["id"]

        response = client.delete(f"/api/admin/items/{item_id}/images/{image_id}")
        assert response.status_code == 200

        item = client.get(f"/api/items/{item_id}").json
        assert item["images"] == []

    def test_item_with_no_images_falls_back_to_placeholder(self, client, app):
        item_id = make_item(app, name="Bare Widget")
        register_and_login(client, "shopper@example.com")

        item = client.get(f"/api/items/{item_id}").json
        assert item["image_url"].endswith("/static/img/placeholder.svg")
        assert item["images"] == []

    def test_cover_image_used_in_catalog_list(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)
        client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": [
                (png_bytes(), "cover.png"),
                (png_bytes(), "second.png"),
            ]},
            content_type="multipart/form-data",
        )
        detail = client.get(f"/api/items/{item_id}").json
        cover_url = detail["images"][0]["image_url"]

        # Catalog list (get_items) uses the batch cover-image query — must
        # agree with the detail page on which image is the cover.
        catalog = client.get("/api/items").json
        listed = next(i for i in catalog if i["id"] == item_id)
        assert listed["image_url"] == cover_url
        assert "images" not in listed  # catalog grid never gets the full gallery

    def test_delete_item_removes_its_images(self, client, app):
        item_id = make_item(app)
        self._login_admin(client, app)
        client.post(
            f"/api/admin/items/{item_id}/images",
            data={"images": (png_bytes(), "photo.png")},
            content_type="multipart/form-data",
        )

        response = client.delete(f"/api/admin/items/{item_id}")
        assert response.status_code == 200

        from app.models.item_image import ItemImage
        with app.app_context():
            assert ItemImage.query.filter_by(item_id=item_id).count() == 0