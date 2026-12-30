"""Browser tests. Each run starts the real app on a free local port with
a temporary SQLite database filled by the demo seed, in demonstration
mode (simulated payments), and drives it with Chromium.

    pip install -r requirements-dev.txt
    python -m playwright install chromium
    pytest e2e
"""
import os
import secrets
import tempfile
import threading

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

ADMIN_EMAIL = "owner@example.com"
ADMIN_PASSWORD = secrets.token_urlsafe(18)   # generated per run, never stored

DESKTOP = {"viewport": {"width": 1440, "height": 900}}
MOBILE = {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}


@pytest.fixture(scope="session")
def base_url():
    from app import create_app
    from app.extensions import db
    from app.models.user import User
    from app.services.seed import seed_demo
    from app.utils.time import utcnow

    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    uploads = tempfile.mkdtemp()
    app = create_app({
        "APP_ENV": "testing", "TESTING": False, "DEV_MODE": False, "DEBUG": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + path.replace("\\", "/"),
        "SECRET_KEY": secrets.token_hex(32), "JWT_SECRET_KEY": secrets.token_hex(32),
        "DEMO_MODE": True, "PAYMENT_PROVIDER": "demo", "PAYSTACK_SECRET_KEY": "",
        "MAIL_BACKEND": "memory", "REQUIRE_EMAIL_VERIFICATION": False,
        "RATELIMIT_ENABLED": False, "UPLOAD_FOLDER": uploads, "STORAGE_BACKEND": "local",
        "ORDER_EXPIRY_INTERVAL_SECONDS": 0, "JWT_COOKIE_SECURE": False,
    })
    with app.app_context():
        db.create_all()
        seed_demo()
        admin = User(email=ADMIN_EMAIL, role="admin", display_name="Owner", email_verified_at=utcnow())
        admin.set_password(ADMIN_PASSWORD)
        db.session.add(admin)
        db.session.commit()

    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    app.config["SITE_URL"] = url
    yield url
    server.shutdown()
    thread.join(timeout=5)
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


class Session:
    """A page plus a record of everything that went wrong on it."""

    def __init__(self, browser, base_url, options):
        self.base = base_url
        self.mobile = bool(options.get("is_mobile"))
        self.context = browser.new_context(accept_downloads=True, **options)
        self.page = self.context.new_page()
        self.page.set_default_timeout(30000)   # generous: slow CI machines
        self.errors, self.failed = [], []
        self.page.on("pageerror", lambda e: self.errors.append(f"{self.page.url}: {e}"))
        self.page.on("console", lambda m: self.errors.append(f"{self.page.url}: {m.text}")
                     if m.type == "error" and "Failed to load resource" not in m.text else None)
        self.page.on("response", lambda r: self.failed.append((r.status, r.request.method, r.url.replace(self.base, "")))
                     if r.status >= 400 else None)

    def go(self, path, wait_for=None):
        self.page.goto(self.base + path, wait_until="networkidle")
        if wait_for:
            self.page.wait_for_selector(wait_for)
        self.assert_fits()

    def assert_fits(self):
        overflow = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"{self.page.url} scrolls sideways by {overflow}px"

    def expect_only(self, *allowed):
        """No script errors, and no failed requests except the ones a
        test caused on purpose: (status, path-prefix) pairs."""
        assert self.errors == []
        unexpected = [f for f in self.failed if not any(f[0] == s and f[2].startswith(p) for s, p in allowed)]
        assert unexpected == []


@pytest.fixture(params=["desktop", "mobile"])
def session(request, browser, base_url):
    s = Session(browser, base_url, DESKTOP if request.param == "desktop" else MOBILE)
    yield s
    s.context.close()


@pytest.fixture
def admin_login():
    def login(s):
        s.page.goto(s.base + "/admin")
        s.page.wait_for_url("**/login?next=*")
        s.page.fill("#email", ADMIN_EMAIL)
        s.page.fill("#password", ADMIN_PASSWORD)
        s.page.click("button[type=submit]")
        s.page.wait_for_url("**/admin")
        s.page.wait_for_selector(".tiles")
    return login
