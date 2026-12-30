"""Delivery fees, promo codes and order totals."""
import pytest

from app.extensions import db
from app.models.coupon import Coupon
from app.models.order import Order
from tests.conftest import VALID_DELIVERY, admin_client, make_item, register_and_login

FEES = {
    "announcement": "", "shipping_standard_fee": 3000, "shipping_express_fee": 7000,
    "free_shipping_threshold": 100000, "low_stock_threshold": 5,
    "support_email": "support@example.com", "support_phone": "",
}
with_fees = pytest.mark.app_config(STORE_DEFAULTS=FEES)


def _coupon(app, **fields):
    with app.app_context():
        db.session.add(Coupon(**{"code": "TEN", "kind": "percent", "value": 10, **fields}))
        db.session.commit()


def _checkout(client, **extra):
    return client.post("/api/cart/checkout", json={"delivery": VALID_DELIVERY, **extra})


def _order(app, order_id):
    with app.app_context():
        o = Order.query.filter_by(order_id=order_id).one()
        return o.subtotal_kobo, o.discount_kobo, o.shipping_kobo, o.amount_kobo


@with_fees
class TestDelivery:
    def test_standard_fee_is_added_to_the_amount_charged(self, client, app):
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=20000), "quantity": 2})
        response = _checkout(client)
        assert _order(app, response.json["order_id"]) == (4_000_000, 0, 300_000, 4_300_000)
        # ...and that is exactly what the gateway was asked to charge.
        fake = app.extensions["payment_gateway"]
        assert fake.transactions[fake.reference_for(response.json["order_id"])]["amount"] == 4_300_000

    def test_standard_is_free_over_the_threshold_but_express_is_not(self, client, app):
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=150000)})
        quote = client.post("/api/cart/quote", json={}).json
        assert [(o["id"], o["fee"]) for o in quote["shipping_options"]] == [("standard", 0), ("express", 7000)]
        assert _order(app, _checkout(client, shipping_method="express").json["order_id"])[2] == 700_000

    def test_unknown_method_refused_before_anything_is_reserved(self, client, app):
        register_and_login(client)
        item_id = make_item(app, stock=4)
        client.post("/api/cart/add", json={"item_id": item_id})
        assert _checkout(client, shipping_method="teleport").status_code == 400
        assert client.get(f"/api/items/{item_id}").json["stock"] == 4


class TestPromoCodes:
    def test_percent_code_reduces_the_total(self, client, app):
        _coupon(app)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=50000)})
        quote = client.post("/api/cart/quote", json={"coupon_code": "ten"}).json   # case-insensitive
        assert (quote["subtotal"], quote["discount"], quote["total"]) == (50000, 5000, 45000)
        order_id = _checkout(client, coupon_code="ten").json["order_id"]
        assert _order(app, order_id) == (5_000_000, 500_000, 0, 4_500_000)

    def test_fixed_code_never_exceeds_the_subtotal(self, client, app):
        _coupon(app, code="BIG", kind="fixed", value=999999)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=4000)})
        quote = client.post("/api/cart/quote", json={"coupon_code": "BIG"}).json
        assert (quote["discount"], quote["total"]) == (4000, 0)

    @pytest.mark.parametrize("fields, fragment", [
        ({"is_active": False}, "isn't valid"),
        ({"min_subtotal": 999999}, "at least"),
        ({"max_uses": 1, "used_count": 1}, "fully used"),
    ])
    def test_unusable_code_is_explained_and_blocks_checkout(self, client, app, fields, fragment):
        _coupon(app, **fields)
        register_and_login(client)
        item_id = make_item(app, price=5000, stock=3)
        client.post("/api/cart/add", json={"item_id": item_id})
        quote = client.post("/api/cart/quote", json={"coupon_code": "TEN"}).json
        assert fragment in quote["coupon"]["error"] and quote["discount"] == 0
        # Checkout never silently drops a discount the customer expects.
        response = _checkout(client, coupon_code="TEN")
        assert response.status_code == 400 and response.json["code"] == "coupon_invalid"
        assert client.get(f"/api/items/{item_id}").json["stock"] == 3     # nothing was reserved
        assert len(client.get("/api/cart").json) == 1                     # and the cart is intact

    def test_use_is_counted_and_returned_if_the_order_expires_unpaid(self, client, app):
        _coupon(app, max_uses=1)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=5000)})
        order_id = _checkout(client, coupon_code="TEN").json["order_id"]
        with app.app_context():
            assert Coupon.query.one().used_count == 1
            from datetime import timedelta
            from app.services.payments import release_expired_holds
            from app.utils.time import utcnow
            Order.query.filter_by(order_id=order_id).update({"expires_at": utcnow() - timedelta(minutes=1)})
            db.session.commit()
            assert release_expired_holds() == 1
            assert Coupon.query.one().used_count == 0

    def test_revenue_excludes_the_discount(self, client, app):
        _coupon(app)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=50000)})
        order_id = _checkout(client, coupon_code="TEN").json["order_id"]
        fake = app.extensions["payment_gateway"]
        client.post("/api/payments/verify", json={"reference": fake.reference_for(order_id)})
        assert admin_client(app).get("/api/admin/stats").json["total_revenue"] == 45000


class TestGuestQuote:
    def test_visitor_cart_is_priced_from_the_database(self, client, app):
        item_id = make_item(app, price=7000, stock=2)
        quote = client.post("/api/cart/quote", json={"lines": [
            {"item_id": item_id, "quantity": 2, "unit_price": 1},      # a price sent by the client is ignored
            {"item_id": 99999, "quantity": 1},                         # gone: reported, not fatal
        ]}).json
        assert quote["subtotal"] == 14000 and quote["lines"][0]["unit_price"] == 7000
        assert len(quote["removed"]) == 1

    def test_guest_cart_merges_into_the_account_capped_at_stock(self, client, app):
        item_id = make_item(app, stock=3)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
        merged = client.post("/api/cart/merge", json={"lines": [
            {"item_id": item_id, "quantity": 5}, {"item_id": 424242, "quantity": 1}]}).json
        assert merged["cart"][0]["quantity"] == 3 and len(merged["skipped"]) == 1
