import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Static assets live in public/static so that Vercel's CDN serves them
# directly (it publishes the `public` folder), while Flask serves the
# very same files at /static/... in local development.
PUBLIC_DIR = os.path.join(BASE_DIR, "public")
STATIC_DIR = os.path.join(PUBLIC_DIR, "static")
# True inside a Vercel serverless function.
ON_VERCEL = bool(os.environ.get("VERCEL"))

# Password hashing for real accounts. pbkdf2:sha256 rather than
# werkzeug's default (scrypt) because scrypt needs OpenSSL scrypt support
# compiled into Python's hashlib, which isn't guaranteed on every
# machine/Python build. pbkdf2 works everywhere. With no iteration count
# given, werkzeug uses its own current default (1,000,000 today), which
# is the point: each guess at a stolen hash costs an attacker that much.
DEFAULT_PASSWORD_HASH_METHOD = "pbkdf2:sha256"


def _env_flag(name, default="false"):
    """Reads a true/false environment variable. One helper so every
    boolean setting parses "true"/"True"/"TRUE" the same way."""
    return os.environ.get(name, default).strip().lower() == "true"


class Config:
    # ------------------------------------------------------------
    # ENVIRONMENT
    # "development", "testing", or "production". Defaults to
    # production on purpose: if someone deploys and forgets to set
    # it, the app gets the strict checks in validate_config() instead
    # of silently running with dev-only shortcuts switched on.
    # ------------------------------------------------------------
    APP_ENV = os.environ.get("APP_ENV", "production").lower()

    # ------------------------------------------------------------
    # DEMO MODE
    # For a public demonstration deployment (a portfolio, a staging
    # preview). It makes three things possible that a real shop must
    # never allow, and says so on every page:
    #   - the SIMULATED payment provider (no money moves),
    #   - emails written to the log instead of being sent,
    #   - a read-only "demo admin" sign-in with customer details masked.
    # It never weakens authentication, authorisation or secrets checks.
    # ------------------------------------------------------------
    DEMO_MODE = _env_flag("DEMO_MODE")

    # The public address of the site, used for links in emails, the
    # payment return URL, canonical URLs and the sitemap.
    SITE_URL = (os.environ.get("SITE_URL")
                or (f"https://{os.environ['VERCEL_PROJECT_PRODUCTION_URL']}"
                    if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else "http://127.0.0.1:5000")).rstrip("/")

    SECRET_KEY = os.environ["SECRET_KEY"]
    JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'tech_shop.db')}"
    )
    # The storefront and the API share one origin, so CORS is off unless
    # another site is explicitly allowed to call the API with cookies.
    ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    JWT_BLOCKLIST_ENABLED = True
    JWT_BLOCKLIST_TOKEN_CHECKS = ["access", "refresh"]
    JWT_TOKEN_LOCATION = ["cookies"]
    # Session cookies are sent over HTTPS only. Vercel serves nothing but
    # HTTPS, so it is on by default there; elsewhere it must be turned on
    # (production refuses to start without it).
    JWT_COOKIE_SECURE = _env_flag("JWT_COOKIE_SECURE", "true" if ON_VERCEL else "false")
    # "Lax" is right while pages and API share a site, which they do.
    # Set JWT_COOKIE_SAMESITE=None only if a frontend on an unrelated
    # domain must call the API; browsers accept that only with Secure
    # (validate_config enforces the pairing).
    JWT_COOKIE_SAMESITE = os.environ.get("JWT_COOKIE_SAMESITE", "Lax")
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    # Scoped to /api/auth so the browser sends the refresh token ONLY to
    # auth endpoints (refresh, logout), never to /api/cart and so on.
    JWT_REFRESH_COOKIE_PATH = "/api/auth"
    JWT_ACCESS_COOKIE_NAME = "ts_access"
    JWT_REFRESH_COOKIE_NAME = "ts_refresh"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    DEBUG = _env_flag("FLASK_DEBUG")
    DEV_MODE = _env_flag("DEV_MODE")
    PASSWORD_HASH_METHOD = DEFAULT_PASSWORD_HASH_METHOD  # tests override this; nothing else should

    # ------------------------------------------------------------
    # RATE LIMIT STORAGE
    # Flask-Limiter reads this key itself. "memory://" keeps counts
    # inside ONE Python process: they reset on every restart and aren't
    # shared between workers, so with 4 gunicorn workers an attacker
    # effectively gets 4x the login attempts. Production should point at
    # a shared store, e.g. redis://localhost:6379/0 (needs the `redis`
    # package installed).
    # ------------------------------------------------------------
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    # Remembered so validate_config can tell "explicitly chose memory"
    # (fine for a single-process deployment) from "never thought about it".
    RATELIMIT_STORAGE_URI_IS_SET = "RATELIMIT_STORAGE_URI" in os.environ

    # ------------------------------------------------------------
    # REVERSE PROXY
    # How many proxies (load balancer, nginx, Render/Heroku router) sit
    # in front of the app. Behind one, request.remote_addr is the
    # PROXY's IP, so every visitor shares a single rate-limit bucket, and
    # one attacker could lock everyone out of login. With N > 0, the app
    # trusts the last N X-Forwarded-For/-Proto/-Host hops to recover
    # the real client IP and scheme.
    # Leave this at 0 unless a proxy really is there: otherwise any
    # client can send a fake X-Forwarded-For and dodge rate limits.
    # ------------------------------------------------------------
    TRUSTED_PROXY_COUNT = int(os.environ.get("TRUSTED_PROXY_COUNT", "1" if ON_VERCEL else "0"))

    # ------------------------------------------------------------
    # EMAIL (see app/services/email.py)
    # console (dev default) | memory (tests) | smtp (production)
    # ------------------------------------------------------------
    MAIL_BACKEND = os.environ.get("MAIL_BACKEND", "console")
    # Checkout needs a verified email address (receipts and refund
    # notices go there). On by default; production refuses to turn it off.
    REQUIRE_EMAIL_VERIFICATION = _env_flag("REQUIRE_EMAIL_VERIFICATION", "true")
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = _env_flag("MAIL_USE_TLS", "true")
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_FROM = os.environ.get("MAIL_FROM", "Tech Shop <no-reply@localhost>")

    # ------------------------------------------------------------
    # PAYMENTS (see app/services/payment_providers.py)
    # PAYMENT_PROVIDER picks the gateway:
    #   paystack: real payments. The SECRET key never leaves the server:
    #             it signs our API calls and verifies webhook signatures.
    #             Test keys start sk_test_ (no real money), live keys
    #             sk_live_.
    #   demo:     a simulated gateway for demonstrations. Orders are
    #             labelled as demo payments everywhere they appear.
    # Unset, it is paystack when a key is present and demo otherwise.
    # ------------------------------------------------------------
    PAYSTACK_SECRET_KEY = (os.environ.get("PAYSTACK_SECRET_KEY") or os.environ.get("PAYSTACK_SK_TEST") or "").strip()
    PAYSTACK_API_BASE = "https://api.paystack.co"
    PAYMENT_PROVIDER = (os.environ.get("PAYMENT_PROVIDER") or ("paystack" if PAYSTACK_SECRET_KEY else "demo")).lower()
    # How long an unpaid order keeps its stock reserved before it expires
    # and the items go back on sale.
    PAYMENT_HOLD_MINUTES = int(os.environ.get("PAYMENT_HOLD_MINUTES", "30"))
    # How often the API's background timer expires unpaid orders
    # (services/background.py). 0 turns the timer off, e.g. on a server
    # where the host's scheduler runs `flask expire-orders` instead.
    ORDER_EXPIRY_INTERVAL_SECONDS = int(os.environ.get("ORDER_EXPIRY_INTERVAL_SECONDS", "300"))

    # ------------------------------------------------------------
    # IMAGE STORAGE (see app/services/storage.py)
    #   local:       files on this machine's disk, served from
    #                /static/uploads/. Right for development and for a
    #                server with a persistent disk.
    #   vercel_blob: Vercel Blob object storage. Needed on Vercel, where
    #                a function's disk is read-only and thrown away.
    # ------------------------------------------------------------
    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "vercel_blob" if os.environ.get("BLOB_READ_WRITE_TOKEN") else "local").lower()
    BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    UPLOAD_FOLDER = os.path.join(STATIC_DIR, "uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
    # Flask rejects any request body bigger than this with a 413 before
    # route code runs: the main defence against someone trying to fill
    # the disk with one giant "image". (Vercel's own request limit is
    # 4.5 MB, so this stays just under it.)
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024

    # Defaults for the settings an admin can change in the dashboard
    # (services/settings.py). Money in whole naira.
    STORE_DEFAULTS = {
        "announcement": "Free standard delivery on orders over ₦250,000",
        "shipping_standard_fee": 3500,
        "shipping_express_fee": 7500,
        "free_shipping_threshold": 250000,
        "low_stock_threshold": 5,
        "support_email": "support@techshop.example",
        "support_phone": "+234 800 000 0000",
    }


# Placeholder values from .env.example. Seeing one of these in
# production means someone copied the template without filling it in.
_PLACEHOLDER_SECRETS = {"", "change-me", "changeme", "secret", "dev", "test"}
_MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Raised at startup when the configuration is unsafe. Failing loudly
    at boot is far better than serving real users with a dev-only
    setting quietly switched on."""


def validate_config(config):
    """Refuses to start a production app with unsafe settings.

    Called from create_app() AFTER any overrides are applied, so it
    checks the configuration the app will actually run with. Development
    and testing skip these checks: dev shortcuts are allowed there.
    """
    if config["APP_ENV"] not in {"development", "testing", "production"}:
        raise ConfigError(
            f"APP_ENV must be development, testing, or production (got {config['APP_ENV']!r})."
        )

    # Checked in EVERY environment: browsers silently reject
    # SameSite=None cookies that aren't also Secure, so this mistake
    # would look like "login works but nothing stays logged in."
    samesite = str(config.get("JWT_COOKIE_SAMESITE", "Lax"))
    if samesite not in {"Lax", "Strict", "None"}:
        raise ConfigError(f"JWT_COOKIE_SAMESITE must be Lax, Strict, or None (got {samesite!r}).")
    if samesite == "None" and not config["JWT_COOKIE_SECURE"]:
        raise ConfigError("JWT_COOKIE_SAMESITE=None requires JWT_COOKIE_SECURE=true (and HTTPS).")

    provider = str(config.get("PAYMENT_PROVIDER") or "")
    if provider not in {"paystack", "demo"}:
        raise ConfigError(f"PAYMENT_PROVIDER must be paystack or demo (got {provider!r}).")
    if config.get("STORAGE_BACKEND", "local") not in {"local", "vercel_blob"}:
        raise ConfigError("STORAGE_BACKEND must be local or vercel_blob.")
    if config.get("STORAGE_BACKEND") == "vercel_blob" and not config.get("BLOB_READ_WRITE_TOKEN"):
        raise ConfigError("STORAGE_BACKEND=vercel_blob requires BLOB_READ_WRITE_TOKEN.")

    # A LIVE key outside production would move real money from a dev
    # machine or a test run. Refused everywhere except production.
    key = str(config.get("PAYSTACK_SECRET_KEY") or "")
    if config["APP_ENV"] != "production" and key.startswith("sk_live_"):
        raise ConfigError("A live Paystack key (sk_live_...) is only allowed with APP_ENV=production.")

    if config["APP_ENV"] != "production":
        return

    problems = []
    demo = bool(config.get("DEMO_MODE"))

    # A real shop must take real payments: a missing key would leave
    # every order unpayable, and a TEST key would accept test cards as
    # payment. The simulated provider is allowed only on a deployment
    # that declares itself a demonstration (DEMO_MODE), which labels
    # every page and every order accordingly.
    if provider == "demo":
        if not demo:
            problems.append("PAYMENT_PROVIDER=demo is only allowed in production together with DEMO_MODE=true.")
    elif not key.startswith("sk_live_") and not (demo and key.startswith("sk_test_")):
        problems.append("PAYSTACK_SECRET_KEY must be a live key (sk_live_...) in production "
                        "(a test key is accepted only with DEMO_MODE=true).")
    if not str(config.get("SITE_URL", "")).startswith("https://"):
        problems.append("SITE_URL must be the site's public https:// address in production.")

    # Must be a deliberate choice in production (see Config). memory://
    # is accepted if set explicitly, e.g. for a single-worker deployment.
    if not config.get("RATELIMIT_STORAGE_URI_IS_SET", True):
        problems.append(
            "RATELIMIT_STORAGE_URI must be set in production "
            "(e.g. redis://..., or memory:// for a single worker)."
        )

    # DEV_MODE makes /api/auth/forgot-password return the raw reset token,
    # so anyone could reset any account's password, admin included.
    if config["DEV_MODE"]:
        problems.append("DEV_MODE must be false in production.")

    # Debug mode turns on the interactive Werkzeug debugger, which can
    # run arbitrary Python code from the browser.
    if config["DEBUG"]:
        problems.append("FLASK_DEBUG must be false in production.")

    # Without Secure, the session cookies are also sent over plain HTTP,
    # where anyone on the network can read them.
    if not config["JWT_COOKIE_SECURE"]:
        problems.append("JWT_COOKIE_SECURE must be true in production (requires HTTPS).")

    for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
        value = config[key] or ""
        if value.lower() in _PLACEHOLDER_SECRETS or len(value) < _MIN_SECRET_LENGTH:
            problems.append(f"{key} must be a random value of at least {_MIN_SECRET_LENGTH} characters.")

    # SQLite is fine for a quick local run, not for real customers: it
    # allows one writer at a time (simultaneous checkouts queue up or
    # fail with "database is locked"), lives in a single file that many
    # hosts wipe on every deploy, and skips the CHECK constraints added
    # in migration e4a7c9d2b6f1.
    if str(config.get("SQLALCHEMY_DATABASE_URI", "")).startswith("sqlite"):
        problems.append("DATABASE_URL must point at PostgreSQL in production (got SQLite).")

    # console logs reset links into the server logs, and memory never
    # delivers anything. Only real SMTP makes password reset work for
    # real users without leaking their links.
    # A demonstration deployment may run without a mail server: nothing
    # is delivered, and the pages say so.
    if config.get("MAIL_BACKEND") != "smtp" and not demo:
        problems.append("MAIL_BACKEND must be smtp in production.")
    if not config.get("REQUIRE_EMAIL_VERIFICATION", True) and not demo:
        problems.append("REQUIRE_EMAIL_VERIFICATION must be true in production.")

    # The test suite swaps in a FAST hash (1 iteration) to keep runs
    # quick. In production that would make stolen password hashes nearly
    # free to crack, so only the real default is allowed.
    if config.get("PASSWORD_HASH_METHOD", DEFAULT_PASSWORD_HASH_METHOD) != DEFAULT_PASSWORD_HASH_METHOD:
        problems.append(f"PASSWORD_HASH_METHOD must be {DEFAULT_PASSWORD_HASH_METHOD!r} in production.")

    if config["SECRET_KEY"] == config["JWT_SECRET_KEY"]:
        problems.append("SECRET_KEY and JWT_SECRET_KEY must be different.")

    if problems:
        raise ConfigError("Unsafe production configuration:\n  - " + "\n  - ".join(problems))
