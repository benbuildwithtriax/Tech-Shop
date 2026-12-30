"""wsgi.py: on a serverless host a start-up failure becomes a page that
names the settings to fix (never their values); elsewhere it stays a
loud crash."""
import importlib
import sys

import pytest

from app.config import ConfigError


def _load(monkeypatch, create_app):
    monkeypatch.setattr("app.create_app", create_app)
    sys.modules.pop("wsgi", None)
    try:
        return importlib.import_module("wsgi")
    finally:
        sys.modules.pop("wsgi", None)


def _get(application, path="/shop"):
    seen = {}
    body = b"".join(application({"REQUEST_METHOD": "GET", "PATH_INFO": path},
                                lambda status, headers: seen.update(status=status, headers=dict(headers))))
    return seen["status"], seen["headers"], body.decode("utf-8")


def _raise(exc):
    def create_app():
        raise exc
    return create_app


def test_serves_the_real_app_when_it_starts(monkeypatch, app):
    assert _load(monkeypatch, lambda: app).app is app


def test_unsafe_configuration_on_vercel_is_explained(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    error = ConfigError("Unsafe production configuration:\n  - DEV_MODE must be false in production.\n"
                        "  - MAIL_BACKEND must be smtp in production.")
    status, headers, body = _get(_load(monkeypatch, _raise(error)).app)
    assert status.startswith("503")
    assert "DEV_MODE must be false in production." in body and "MAIL_BACKEND must be smtp" in body
    assert headers["Cache-Control"] == "no-store" and headers["X-Robots-Tag"] == "noindex"


def test_missing_setting_on_vercel_names_it(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    status, _, body = _get(_load(monkeypatch, _raise(KeyError("SECRET_KEY"))).app, "/api/health")
    assert status.startswith("503") and "SECRET_KEY is not set." in body


def test_other_failures_on_vercel_reveal_nothing_but_the_type(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    error = RuntimeError("could not connect: postgresql://user:hunter2@host/db")
    _, _, body = _get(_load(monkeypatch, _raise(error)).app)
    assert "RuntimeError" in body and "hunter2" not in body and "postgresql" not in body


def test_failure_anywhere_else_still_crashes(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    with pytest.raises(ConfigError):
        _load(monkeypatch, _raise(ConfigError("nope")))
