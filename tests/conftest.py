import io
import os
import shutil
import tempfile

# Must be set before `app.config` is imported anywhere, since Config
# reads these from os.environ at class-definition time and raises
# KeyError otherwise.
# Test-only keys (32+ chars so PyJWT doesn't warn). setdefault runs
# before load_dotenv() in app/config.py, and load_dotenv never
# overwrites an existing variable, so tests never use your real keys.
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-real-use-0001")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-not-for-real-use-01")

import pytest
from sqlalchemy.engine import make_url

from app import create_app
from app.extensions import db as _db, limiter as _limiter
from app.models.user import User
from app.models.item import Item
from app.models.category import Category
from app.models.purchase import Purchase


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "app_config(**settings): extra config for the `app` fixture, applied at creation time",
    )


@pytest.fixture
def app(request):
    """A fresh Flask app + fresh SQLite file per test.

    A real file (not sqlite:///:memory:) because an in-memory SQLite
    DB is per-connection — Flask-SQLAlchemy can open more than one
    connection across a test, which would silently make your tables
    disappear mid-test. A tempfile sidesteps that entirely.

    A test (or a whole test class/module) can change settings that must
    be known when the app is BUILT, with a marker, e.g.
        @pytest.mark.app_config(RATELIMIT_ENABLED=True)
    Some settings can't be flipped on a running app: the rate limiter
    only creates its counter storage if it was enabled at startup.
    """
    upload_dir = tempfile.mkdtemp()

    # Which database the tests run on:
    # - default: a throwaway SQLite file per test (fast, zero setup);
    # - TEST_DATABASE_URL set: that PostgreSQL database, which is how
    #   production runs, so dialect differences (Decimal AVG, timezones,
    #   strict GROUP BY, real FK/CHECK enforcement) get caught by tests:
    #     TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/techshop_test pytest
    # Every test drops ALL tables at the end, so the PostgreSQL database
    # must be a dedicated, disposable one (enforced just below).
    pg_test_url = os.environ.get("TEST_DATABASE_URL")
    if pg_test_url:
        assert make_url(pg_test_url).database and "test" in make_url(pg_test_url).database, (
            "TEST_DATABASE_URL must name a dedicated test database (name containing 'test'); "
            "the suite drops every table in it after each test."
        )
        db_fd = db_path = None
        test_db_uri = pg_test_url
    else:
        db_fd, db_path = tempfile.mkstemp(suffix=".db")
        test_db_uri = f"sqlite:///{db_path}"

    marker = request.node.get_closest_marker("app_config")
    extra_settings = marker.kwargs if marker else {}

    # Passed INTO create_app() rather than set afterwards: the database
    # URI is read once, inside db.init_app(), so setting it later (or
    # via os.environ after `app` has been imported) has no effect.
    # That mistake previously pointed every test at the real
    # tech_shop.db and wiped it in teardown.
    flask_app = create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": test_db_uri,
        "JWT_COOKIE_CSRF_PROTECT": False,  # CSRF double-submit is flask-jwt-extended's own mechanism, not our business logic — no need to re-test a library
        "RATELIMIT_ENABLED": False,
        # ONE pbkdf2 iteration instead of ~1,000,000. Real hashing is
        # slow on purpose (it's what makes stolen hashes hard to crack),
        # and every test registers at least one user, so the real setting
        # alone made the suite take ~7 minutes. Tests check hashing
        # *behaviour* (right password works, wrong one fails), which is
        # identical at any iteration count. validate_config() refuses this
        # setting in production.
        "PASSWORD_HASH_METHOD": "pbkdf2:sha256:1",
        # Emails are captured in app.extensions["email_outbox"] instead of
        # being sent, so tests can check exactly what would go out.
        "MAIL_BACKEND": "memory",
        # Most tests register and check out straight away; making each one
        # click an emailed link would only add noise. test_email_verification.py
        # turns it back on (@pytest.mark.app_config) and tests it properly.
        "REQUIRE_EMAIL_VERIFICATION": False,
        # A fixed TEST key so webhook signatures can be computed in tests.
        # Paystack itself is never called: see FakePaystack below.
        "PAYSTACK_SECRET_KEY": "sk_test_suite_only_key",
        "PAYMENT_PROVIDER": "paystack",
        # Existing tests assert exact order amounts, so delivery is free
        # by default here; tests/test_pricing.py sets real fees.
        "STORE_DEFAULTS": {
            "announcement": "", "shipping_standard_fee": 0, "shipping_express_fee": 0,
            "free_shipping_threshold": 0, "low_stock_threshold": 5,
            "support_email": "support@example.com", "support_phone": "",
        },
        # Lets the reset-password tests read the raw token straight from
        # the forgot-password response.
        "DEV_MODE": True,
        # Isolated per-test upload folder — tests should never write
        # into the real uploads folder.
        "UPLOAD_FOLDER": upload_dir,
        **extra_settings,  # from @pytest.mark.app_config(...), applied last so it wins
    })
    # The limiter is one module-level object shared by every app, so its
    # on/off switch must be set explicitly per test. Otherwise one
    # rate-limit test would leave limiting on for every test after it.
    _limiter.enabled = flask_app.config["RATELIMIT_ENABLED"]
    # Every test talks to a fake Paystack (services/payment_providers.gateway()
    # uses this when present), so the suite never touches the internet.
    flask_app.extensions["payment_gateway"] = FakePaystack()

    with flask_app.app_context():
        # Safety net: refuse to run (and later drop_all) on anything but
        # the test database chosen above. If this ever fails, the
        # override above has stopped taking effect. Fix that; never
        # delete this check. Compared field by field, because str(url)
        # masks the password ("***") and would never match.
        actual, expected = _db.engine.url, make_url(test_db_uri)
        assert (actual.drivername, actual.host, actual.port, actual.database) == \
               (expected.drivername, expected.host, expected.port, expected.database), \
               f"Test app is using {actual}, not the test DB"

        _db.drop_all()   # leftovers from an interrupted earlier run (PostgreSQL persists)
        _db.create_all()
        yield flask_app
        _db.session.remove()
        _db.drop_all()
        _db.engine.dispose()  # release connections / the file handle so Windows can delete it

    if db_path:
        os.close(db_fd)
        os.unlink(db_path)
    shutil.rmtree(upload_dir, ignore_errors=True)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    return _db


# ------------------------------------------------------------
# Shared helpers — every test file needs "make a user" and
# "make an item," so they live here instead of being copy-pasted.
# ------------------------------------------------------------

def register_and_login(client, email="customer@example.com", password="password123"):
    client.post("/api/auth/register", json={"email": email, "password": password})
    return client.post("/api/auth/login", json={"email": email, "password": password})


def make_admin(app, email="admin@example.com", password="password123"):
    with app.app_context():
        user = User(email=email, role="admin")
        user.set_password(password)
        _db.session.add(user)
        _db.session.commit()
    return email, password


def image_bytes(image_format="PNG", size=(4, 4), color=(200, 30, 30)):
    """A REAL, tiny image as an in-memory file. Uploads are now checked
    by content (Pillow must decode them), so the old fake
    b"\\x89PNG..." signature-only bytes no longer pass, by design."""
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=image_format)
    buffer.seek(0)
    return buffer


def png_bytes():
    return image_bytes("PNG")


VALID_DELIVERY = {
    "recipient_name": "Ada Obi",
    "phone": "0803 123 4567",
    "address_line1": "12 Allen Avenue",
    "city": "Ikeja",
    "state": "Lagos",
}


def checkout(client, delivery=None, pay=True):
    """POST /cart/checkout with valid delivery details (or the given
    ones), then, by default, PAY for the order the way a real customer
    returning from Paystack does: through POST /payments/verify, against
    the fake Paystack. pay=False leaves it awaiting payment.
    Returns the checkout response."""
    response = client.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY if delivery is None else delivery})
    if pay and response.status_code == 201:
        fake = client.application.extensions["payment_gateway"]
        client.post("/api/payments/verify", json={"reference": fake.reference_for(response.json["order_id"])})
    return response


class FakePaystack:
    """Stands in for services.payments.PaystackClient in tests.

    Mirrors what the real API does for our calls: initialize() records
    the transaction and returns a checkout URL; verify() reports it;
    refund() records the request (or raises refund_error). By default every payment SUCCEEDS for exactly the amount
    requested. Tests change that per reference with `outcomes`, e.g.
        fake.outcomes[ref] = {"status": "failed"}
        fake.outcomes[ref] = {"amount": 100}    # someone paid ₦1
    """

    def __init__(self):
        self.transactions = {}   # reference -> {"amount", "email", "order_id"}
        self.outcomes = {}       # reference -> overrides for verify()
        self.verify_calls = []
        self.refunds = []         # every refund() call, in order
        self.refund_error = None  # set to a PaymentError to make refund() fail
        self.refund_result = {"status": "pending"}

    def initialize(self, *, email, amount_kobo, reference, callback_url, metadata):
        self.transactions[reference] = {"amount": amount_kobo, "email": email, "order_id": metadata["order_id"]}
        return f"https://checkout.paystack.test/{reference}"

    def verify(self, reference):
        self.verify_calls.append(reference)
        tx = self.transactions.get(reference, {"amount": 0})
        data = {"id": 4242, "status": "success", "reference": reference, "amount": tx["amount"],
                "currency": "NGN", "channel": "card"}
        data.update(self.outcomes.get(reference, {}))
        return data

    def refund(self, *, reference, amount_kobo, note):
        self.refunds.append({"reference": reference, "amount": amount_kobo, "note": note})
        if self.refund_error is not None:
            raise self.refund_error
        return {"id": 9000 + len(self.refunds), **self.refund_result}

    def reference_for(self, order_id):
        """The most recent payment reference started for an order."""
        refs = [r for r, tx in self.transactions.items() if tx["order_id"] == order_id]
        return refs[-1] if refs else None


def admin_client(app, email="admin@example.com", password="password123"):
    """A SEPARATE test client logged in as admin. Lets a test act as a
    customer (the `client` fixture) and an admin side by side, without
    one login's cookies overwriting the other's."""
    make_admin(app, email, password)
    admin = app.test_client()
    admin.post("/api/auth/login", json={"email": email, "password": password})
    return admin


def make_item(app, name="Test Widget", price=1000, stock=10, category_id=None):
    with app.app_context():
        item = Item(name=name, price=price, stock=stock, category_id=category_id)
        _db.session.add(item)
        _db.session.commit()
        return item.id

def make_purchase(app, user_id, item_id, quantity=1, price=1000, status="fulfilled", payment_status="paid"):
    """A purchase inserted directly (no cart/checkout), with its own PAID
    order, the way a completed checkout leaves it."""
    import uuid
    from app.models.order import Order
    with app.app_context():
        order_id = str(uuid.uuid4())
        _db.session.add(Order(order_id=order_id, user_id=user_id, payment_status=payment_status,
                              amount_kobo=price * quantity * 100))
        purchase = Purchase(
            user_id=user_id, item_id=item_id, item_name="Test Item", order_id=order_id,
            quantity=quantity, price_at_purchase=price, status=status,
        )
        _db.session.add(purchase)
        _db.session.commit()
        return purchase.id    