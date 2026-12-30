from flask import request

from app import create_app


def _bare_app(**overrides):
    """A throwaway app for checks that never touch the database (an
    in-memory SQLite URI is never actually opened here)."""
    return create_app({"APP_ENV": "testing", "SQLALCHEMY_DATABASE_URI": "sqlite://", **overrides})


class TestSecurityHeaders:
    def test_headers_on_every_response(self, client):
        response = client.get("/api/health")
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    def test_headers_also_on_errors(self, client):
        response = client.get("/no-such-route")
        assert response.status_code == 404
        assert response.headers["X-Content-Type-Options"] == "nosniff"

    def test_no_hsts_outside_production(self, client):
        # HSTS on a plain-HTTP dev server would lock the browser out of
        # http://localhost for a year.
        assert "Strict-Transport-Security" not in client.get("/api/health").headers


class TestProxyHandling:
    def _remote_addr_seen(self, app, forwarded_for):
        @app.route("/_whoami")
        def _whoami():
            return request.remote_addr
        return app.test_client().get(
            "/_whoami",
            headers={"X-Forwarded-For": forwarded_for},
            environ_base={"REMOTE_ADDR": "10.0.0.1"},  # the "proxy"
        ).get_data(as_text=True)

    def test_forwarded_for_ignored_by_default(self):
        # No proxy configured, so a client-supplied header must NOT be
        # trusted, or anyone could fake their IP to dodge rate limits.
        assert self._remote_addr_seen(_bare_app(), "203.0.113.9") == "10.0.0.1"

    def test_forwarded_for_trusted_behind_one_proxy(self):
        assert self._remote_addr_seen(_bare_app(TRUSTED_PROXY_COUNT=1), "203.0.113.9") == "203.0.113.9"
