from tests.conftest import register_and_login

ACCESS = "ts_access"  # JWT_ACCESS_COOKIE_NAME
REFRESH = "ts_refresh"  # JWT_REFRESH_COOKIE_NAME


def _copy_tokens(client):
    """What an attacker who stole the cookies would hold."""
    access = client.get_cookie(ACCESS)
    refresh = client.get_cookie(REFRESH, path="/api/auth")
    assert access is not None and refresh is not None
    return access.value, refresh.value


def _restore_tokens(client, access, refresh):
    """Puts the copied tokens back after logout cleared them."""
    client.set_cookie(ACCESS, access)
    client.set_cookie(REFRESH, refresh, path="/api/auth")


class TestLogoutRevokesTokens:
    def test_copied_tokens_stop_working_after_logout(self, client):
        # Regression: logout used to only clear cookies, so a copied
        # refresh token kept minting new sessions for up to 30 days.
        register_and_login(client)
        access, refresh = _copy_tokens(client)

        assert client.post("/api/auth/logout").status_code == 200
        _restore_tokens(client, access, refresh)

        assert client.get("/api/auth/me").status_code == 401        # access token revoked
        assert client.post("/api/auth/refresh").status_code == 401  # refresh token revoked

    def test_logout_only_ends_this_session(self, client, app):
        # Same account on a second device: logging out here must not log
        # that one out ("everywhere" is what a password change does).
        register_and_login(client)
        other_device = app.test_client()
        other_device.post("/api/auth/login", json={"email": "customer@example.com", "password": "password123"})

        client.post("/api/auth/logout")

        assert other_device.get("/api/auth/me").status_code == 200
        assert other_device.post("/api/auth/refresh").status_code == 200

    def test_logout_without_session_is_harmless(self, client):
        assert client.post("/api/auth/logout").status_code == 200

    def test_forged_token_is_not_recorded(self, client, app, db):
        # Only tokens with a valid signature are revoked, so the table
        # can't be filled with junk by anonymous requests.
        from app.models.revoked_token import RevokedToken
        client.set_cookie(ACCESS, "not.a.real-token")
        assert client.post("/api/auth/logout").status_code == 200
        assert RevokedToken.query.count() == 0

    def test_logging_out_twice_records_each_token_once(self, client, db):
        from app.models.revoked_token import RevokedToken
        register_and_login(client)
        access, refresh = _copy_tokens(client)
        client.post("/api/auth/logout")
        _restore_tokens(client, access, refresh)
        client.post("/api/auth/logout")
        assert RevokedToken.query.count() == 2  # one access + one refresh, not four
