import pytest

from tests.conftest import register_and_login, make_item


@pytest.fixture
def csrf_client(app, client):
    """The shared fixture turns CSRF off so other tests can skip the
    header bookkeeping. These tests turn it back ON, because the
    behaviour under test only exists with it on. flask-jwt-extended
    reads this setting per request, so flipping it here takes effect."""
    app.config["JWT_COOKIE_CSRF_PROTECT"] = True
    register_and_login(client)
    return client


def _cookie(client, name):
    cookie = client.get_cookie(name)
    assert cookie is not None, f"expected a {name} cookie"
    return cookie.value


class TestCsrfProtection:
    def test_state_changing_request_without_csrf_header_rejected(self, csrf_client, app):
        item_id = make_item(app)
        response = csrf_client.post("/api/cart/add", json={"item_id": item_id})
        assert response.status_code == 401

    def test_state_changing_request_with_csrf_header_accepted(self, csrf_client, app):
        item_id = make_item(app)
        response = csrf_client.post(
            "/api/cart/add",
            json={"item_id": item_id},
            headers={"X-CSRF-TOKEN": _cookie(csrf_client, "csrf_access_token")},
        )
        assert response.status_code == 201

    def test_refresh_rotates_csrf_token(self, csrf_client, app):
        # This is the server-side behaviour that broke the frontend:
        # after /auth/refresh, the OLD csrf value is rejected and only
        # the NEW cookie value works. authFetch must re-read the cookie
        # before replaying a request (see buildAuthHeaders in utils.js).
        item_id = make_item(app)
        old_csrf = _cookie(csrf_client, "csrf_access_token")

        refresh = csrf_client.post(
            "/api/auth/refresh",
            headers={"X-CSRF-TOKEN": _cookie(csrf_client, "csrf_refresh_token")},
        )
        assert refresh.status_code == 200

        new_csrf = _cookie(csrf_client, "csrf_access_token")
        assert new_csrf != old_csrf

        stale = csrf_client.post("/api/cart/add", json={"item_id": item_id}, headers={"X-CSRF-TOKEN": old_csrf})
        assert stale.status_code == 401

        fresh = csrf_client.post("/api/cart/add", json={"item_id": item_id}, headers={"X-CSRF-TOKEN": new_csrf})
        assert fresh.status_code == 201
