import pytest

from tests.conftest import register_and_login


# Every test in this file runs with rate limiting ON (it's off for the
# rest of the suite so tests can log in freely). Each test gets a fresh
# app, and so fresh, empty counters.
pytestmark = pytest.mark.app_config(RATELIMIT_ENABLED=True)


def _login(client, email, password, ip):
    # environ_base sets the client IP, so each test can control which
    # per-IP bucket a request lands in.
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        environ_base={"REMOTE_ADDR": ip},
    )


class TestPerAccountLoginLimit:
    def test_failed_logins_from_many_ips_still_get_blocked(self, client, app):
        # An attacker rotating IPs dodges the per-IP limit (5/min), but
        # the per-account limit (10 failures/hour) still stops them.
        client.post("/api/auth/register", json={"email": "victim@example.com", "password": "password123"},
                    environ_base={"REMOTE_ADDR": "198.51.100.1"})

        statuses = [_login(client, "victim@example.com", "wrong-guess", f"203.0.113.{i}").status_code
                    for i in range(11)]
        assert statuses[:10] == [401] * 10
        assert statuses[10] == 429

    def test_counter_ignores_case(self, client, app):
        statuses = [_login(client, email, "wrong", f"203.0.113.{i}").status_code
                    for i, email in enumerate(["Victim@Example.com", "victim@example.com"] * 5 + ["VICTIM@example.com"])]
        assert statuses[-1] == 429

    def test_successful_logins_do_not_use_up_the_limit(self, client, app):
        client.post("/api/auth/register", json={"email": "me@example.com", "password": "password123"},
                    environ_base={"REMOTE_ADDR": "198.51.100.1"})
        for i in range(12):  # more than the 10/hour allowance, each from a fresh IP
            assert _login(client, "me@example.com", "password123", f"203.0.113.{i}").status_code == 200


class TestPasswordConfirmingRoutes:
    def test_wrong_current_password_is_rate_limited(self, client, app):
        register_and_login(client)  # comes from the test client's default IP
        statuses = [
            client.patch("/api/profile/password", json={
                "current_password": "wrong", "new_password": "new-password-1", "confirm_password": "new-password-1",
            }).status_code
            for _ in range(6)
        ]
        assert statuses[:5] == [401] * 5
        assert statuses[5] == 429


class TestLoginTiming:
    def test_unknown_email_still_runs_a_password_check(self, client, app, monkeypatch):
        # Can't reliably measure milliseconds in a test, so assert the
        # mechanism instead: the unknown-email path performs a hash check.
        import app.routes.auth as auth_routes
        calls = []
        real = auth_routes.check_password_hash
        monkeypatch.setattr(auth_routes, "check_password_hash", lambda h, p: calls.append(1) or real(h, p))

        response = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "whatever"})
        assert response.status_code == 401
        assert calls == [1]
