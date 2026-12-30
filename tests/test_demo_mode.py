"""Demonstration deployments: simulated payments and the read-only
demo admin. The tests that matter most here are the refusals."""
import pytest

from app.config import ConfigError, validate_config
from app.extensions import db
from app.models.order import Order
from app.models.user import User
from tests.conftest import VALID_DELIVERY, admin_client, make_item, register_and_login
from tests.test_config import _safe_production_config

demo_payments = pytest.mark.app_config(PAYMENT_PROVIDER="demo", DEMO_MODE=True)


def _use_demo_gateway(app):
    app.extensions.pop("payment_gateway", None)   # the suite's fake would otherwise stand in


def _demo_viewer(app):
    with app.app_context():
        viewer = User(email="viewer@example.com", role="demo")
        viewer.set_password("irrelevant-never-used")
        db.session.add(viewer)
        db.session.commit()


def _place_order(client, app):
    item_id = make_item(app, price=15000, stock=5)
    register_and_login(client)
    client.post("/api/cart/add", json={"item_id": item_id})
    response = client.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY})
    assert response.status_code == 201
    return response.json, item_id


@demo_payments
class TestSimulatedPayments:
    def test_successful_demo_payment_is_recorded_and_labelled(self, client, app):
        _use_demo_gateway(app)
        body, _ = _place_order(client, app)
        assert "/checkout/demo-payment?reference=" in body["authorization_url"]
        reference = body["authorization_url"].split("reference=")[1]

        # Returning without choosing an outcome pays for nothing.
        assert client.post("/api/payments/verify", json={"reference": reference}).json["payment_status"] == "awaiting_payment"

        assert client.post(f"/api/payments/demo/{reference}", json={"outcome": "success"}).status_code == 200
        verified = client.post("/api/payments/verify", json={"reference": reference}).json
        assert (verified["payment_status"], verified["payment_provider"], verified["payment_channel"]) == (
            "paid", "demo", "demo")
        # The outcome can't be changed afterwards.
        assert client.post(f"/api/payments/demo/{reference}", json={"outcome": "failed"}).status_code == 409

    def test_failed_demo_payment_leaves_the_order_unpaid(self, client, app):
        _use_demo_gateway(app)
        body, _ = _place_order(client, app)
        reference = body["authorization_url"].split("reference=")[1]
        client.post(f"/api/payments/demo/{reference}", json={"outcome": "failed"})
        assert client.post("/api/payments/verify", json={"reference": reference}).json["payment_status"] == "awaiting_payment"

    def test_only_the_orders_owner_can_complete_it(self, client, app):
        _use_demo_gateway(app)
        body, _ = _place_order(client, app)
        reference = body["authorization_url"].split("reference=")[1]
        stranger = app.test_client()
        register_and_login(stranger, email="stranger@example.com")
        assert stranger.post(f"/api/payments/demo/{reference}", json={"outcome": "success"}).status_code == 404
        assert app.test_client().post(f"/api/payments/demo/{reference}", json={"outcome": "success"}).status_code == 401

    def test_cancelling_a_demo_order_completes_its_refund_immediately(self, client, app):
        _use_demo_gateway(app)
        body, item_id = _place_order(client, app)
        reference = body["authorization_url"].split("reference=")[1]
        client.post(f"/api/payments/demo/{reference}", json={"outcome": "success"})
        client.post("/api/payments/verify", json={"reference": reference})
        response = admin_client(app).patch(f"/api/admin/orders/{body['order_id']}/status", json={"status": "cancelled"})
        assert response.json["refund_status"] == "processed"
        assert client.get(f"/api/items/{item_id}").json["stock"] == 5


class TestDemoEndpointsAreClosedOnARealShop:
    def test_demo_payment_endpoint_does_not_exist(self, client, app):
        body, _ = _place_order(client, app)     # PAYMENT_PROVIDER=paystack (the suite default)
        with app.app_context():
            reference = Order.query.one().paystack_reference
        assert client.post(f"/api/payments/demo/{reference}", json={"outcome": "success"}).status_code == 404
        with app.app_context():
            assert Order.query.one().payment_status == "awaiting_payment"

    def test_demo_admin_sign_in_does_not_exist(self, client, app):
        _demo_viewer(app)
        assert client.post("/api/auth/demo-admin").status_code == 404

    def test_production_refuses_the_demo_provider_without_demo_mode(self):
        with pytest.raises(ConfigError):
            validate_config(_safe_production_config(PAYMENT_PROVIDER="demo", PAYSTACK_SECRET_KEY=""))

    def test_production_demo_mode_is_an_explicit_opt_in(self):
        validate_config(_safe_production_config(
            DEMO_MODE=True, PAYMENT_PROVIDER="demo", PAYSTACK_SECRET_KEY="", MAIL_BACKEND="console",
            REQUIRE_EMAIL_VERIFICATION=False))
        # Demo mode never relaxes the checks that protect accounts.
        for unsafe in ({"DEV_MODE": True}, {"JWT_COOKIE_SECURE": False}, {"SECRET_KEY": "change-me"},
                       {"SQLALCHEMY_DATABASE_URI": "sqlite:///x.db"}):
            with pytest.raises(ConfigError):
                validate_config(_safe_production_config(DEMO_MODE=True, PAYMENT_PROVIDER="demo", **unsafe))


@pytest.mark.app_config(DEMO_MODE=True)
class TestReadOnlyDemoAdmin:
    def test_sign_in_needs_no_credentials_and_can_read(self, client, app):
        _demo_viewer(app)
        response = client.post("/api/auth/demo-admin")
        assert response.status_code == 200 and response.json["user"]["role"] == "demo"
        for path in ("dashboard", "analytics", "orders", "customers", "inventory", "coupons", "settings", "items"):
            assert client.get(f"/api/admin/{path}").status_code == 200, path

    def test_every_change_is_refused(self, client, app):
        _demo_viewer(app)
        item_id = make_item(app, stock=5)
        client.post("/api/auth/demo-admin")
        attempts = [
            client.post("/api/admin/items", json={"name": "X", "price": 1}),
            client.put(f"/api/admin/items/{item_id}", json={"price": 1}),
            client.delete(f"/api/admin/items/{item_id}"),
            client.put(f"/api/admin/items/{item_id}/variants", json={"variants": []}),
            client.post(f"/api/admin/items/{item_id}/images/url", json={"url": "https://example.com/a.png"}),
            client.post("/api/admin/categories", json={"name": "X"}),
            client.post("/api/admin/brands", json={"name": "X"}),
            client.post("/api/admin/coupons", json={"code": "FREE", "kind": "percent", "value": 100}),
            client.put("/api/admin/settings", json={"shipping_standard_fee": 0}),
            client.post("/api/admin/inventory/adjust", json={"item_id": item_id, "delta": 5, "reason": "restock"}),
            client.patch("/api/admin/orders/whatever/status", json={"status": "cancelled"}),
            client.post("/api/admin/orders/whatever/refund"),
        ]
        assert [r.status_code for r in attempts] == [403] * len(attempts)
        assert all(r.json["code"] == "demo_read_only" for r in attempts)
        with app.app_context():
            from app.models.item import Item
            assert db.session.get(Item, item_id).price == 1000

    def test_customer_details_are_masked(self, client, app):
        shopper = app.test_client()
        item_id = make_item(app)
        register_and_login(shopper, email="private.person@example.com")
        shopper.post("/api/cart/add", json={"item_id": item_id})
        order_id = shopper.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY}).json["order_id"]

        _demo_viewer(app)
        client.post("/api/auth/demo-admin")
        pages = [client.get("/api/admin/orders"), client.get(f"/api/admin/orders/{order_id}"),
                 client.get("/api/admin/customers"), client.get("/api/admin/dashboard")]
        customer_id = pages[2].json["customers"][0]["id"]
        pages.append(client.get(f"/api/admin/customers/{customer_id}"))
        for page in pages:
            text = page.get_data(as_text=True)
            for secret in ("private.person", "12 Allen Avenue", "Ada Obi", "8031234567"):
                assert secret not in text, (page.request.path, secret)
        # ...and it can't be recovered by searching for it.
        assert client.get("/api/admin/orders?q=private.person").json["total"] == 0

    def test_demo_viewer_cannot_shop(self, client, app):
        _demo_viewer(app)
        item_id = make_item(app)
        client.post("/api/auth/demo-admin")
        client.post("/api/cart/add", json={"item_id": item_id})
        assert client.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY}).status_code == 403
