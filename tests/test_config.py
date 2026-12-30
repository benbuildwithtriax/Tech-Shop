import pytest

from app.config import ConfigError, validate_config


def _safe_production_config(**changes):
    """A production config that passes every check. Each test flips
    exactly one setting to prove that setting alone is enough to block
    startup."""
    config = {
        "APP_ENV": "production",
        "DEV_MODE": False,
        "DEBUG": False,
        "JWT_COOKIE_SECURE": True,
        "SECRET_KEY": "a" * 64,
        "JWT_SECRET_KEY": "b" * 64,
        "JWT_COOKIE_SAMESITE": "Lax",
        "RATELIMIT_STORAGE_URI_IS_SET": True,
        "MAIL_BACKEND": "smtp",
        "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://shop@db.internal/techshop",
        "PAYSTACK_SECRET_KEY": "sk_live_" + "x" * 40,
        "PAYMENT_PROVIDER": "paystack",
        "SITE_URL": "https://shop.example.com",
        "STORAGE_BACKEND": "local",
        "DEMO_MODE": False,
    }
    config.update(changes)
    return config


class TestProductionConfigValidation:
    def test_safe_production_config_passes(self):
        validate_config(_safe_production_config())  # must not raise

    @pytest.mark.parametrize("changes", [
        {"DEV_MODE": True},                 # would leak password-reset tokens
        {"DEBUG": True},                    # interactive debugger = remote code execution
        {"JWT_COOKIE_SECURE": False},       # session cookies sent over plain HTTP
        {"SECRET_KEY": "change-me"},        # placeholder copied from .env.example
        {"JWT_SECRET_KEY": "short"},        # too short to resist brute force
        {"JWT_SECRET_KEY": "a" * 64},       # same value as SECRET_KEY
        {"PASSWORD_HASH_METHOD": "pbkdf2:sha256:1"},  # the fast test-only hash
        {"RATELIMIT_STORAGE_URI_IS_SET": False},      # limiter storage never chosen
        {"MAIL_BACKEND": "console"},                  # reset links would land in logs
        {"SQLALCHEMY_DATABASE_URI": "sqlite:///tech_shop.db"},  # single-writer file DB
        {"PAYSTACK_SECRET_KEY": "sk_test_" + "x" * 40},          # test key: fake cards would "pay"
        {"PAYSTACK_SECRET_KEY": ""},                             # orders could never be paid
        {"PAYMENT_PROVIDER": "demo"},                            # simulated payments on a real shop
        {"SITE_URL": "http://127.0.0.1:5000"},                   # emailed links would point at localhost
        {"REQUIRE_EMAIL_VERIFICATION": False},                   # receipts to unproven addresses
    ])
    def test_unsafe_setting_blocks_startup(self, changes):
        with pytest.raises(ConfigError):
            validate_config(_safe_production_config(**changes))

    def test_development_allows_dev_shortcuts(self):
        validate_config(_safe_production_config(
            APP_ENV="development", DEV_MODE=True, DEBUG=True, JWT_COOKIE_SECURE=False, PAYSTACK_SECRET_KEY="sk_test_x",
        ))

    def test_samesite_none_requires_secure_in_every_environment(self):
        with pytest.raises(ConfigError):
            validate_config(_safe_production_config(
                APP_ENV="development", JWT_COOKIE_SAMESITE="None", JWT_COOKIE_SECURE=False, PAYSTACK_SECRET_KEY="sk_test_x",
            ))

    def test_live_paystack_key_refused_outside_production(self):
        with pytest.raises(ConfigError):
            validate_config(_safe_production_config(APP_ENV="development"))  # carries the sk_live_ key

    def test_unknown_environment_rejected(self):
        with pytest.raises(ConfigError):
            validate_config(_safe_production_config(APP_ENV="prod"))


class TestTestSuiteIsolation:
    def test_app_fixture_never_uses_project_database(self, app):
        # Regression guard: this suite once ran against (and wiped)
        # the real tech_shop.db because the URI was set too late.
        assert "tech_shop.db" not in app.config["SQLALCHEMY_DATABASE_URI"]
