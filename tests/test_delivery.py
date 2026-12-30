import pytest

from app.extensions import db as _db
from app.models.item import Item
from app.models.order import Order
from tests.conftest import VALID_DELIVERY, admin_client, checkout, make_item, register_and_login


@pytest.fixture
def cart_with_item(client, app):
    """A logged-in customer with one item (stock 10) in their cart."""
    register_and_login(client)
    item_id = make_item(app, stock=10)
    client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
    return item_id


def _stock(app, item_id):
    with app.app_context():
        return _db.session.get(Item, item_id).stock


class TestCheckoutRequiresDelivery:
    def test_missing_delivery_rejected_and_nothing_written(self, client, app, cart_with_item):
        response = client.post("/api/cart/checkout", json={})
        assert response.status_code == 400
        assert set(response.json["errors"]) >= {"recipient_name", "phone", "address_line1", "city", "state"}

        # Validation happens BEFORE any write: no order, stock untouched,
        # cart still full.
        assert _stock(app, cart_with_item) == 10
        assert len(client.get("/api/cart").json) == 1
        with app.app_context():
            assert Order.query.count() == 0

    @pytest.mark.parametrize("field, bad_value, expected", [
        ("phone", "12345", "Nigerian mobile"),
        ("phone", "0603 123 4567", "Nigerian mobile"),   # not a mobile prefix
        ("state", "Lagos State", "Choose a state"),
        ("recipient_name", "   ", "required"),           # blank after trimming
        ("address_line1", "x", "between 5 and 200"),
    ])
    def test_invalid_field_gets_specific_message(self, client, cart_with_item, field, bad_value, expected):
        response = checkout(client, {**VALID_DELIVERY, field: bad_value})
        assert response.status_code == 400
        assert expected in response.json["errors"][field][0]


class TestDeliveryIsStoredAndShown:
    def test_order_stores_normalised_delivery(self, client, app, cart_with_item):
        response = checkout(client, {**VALID_DELIVERY, "phone": "+234 803-123-4567", "notes": "  Call on arrival  "})
        assert response.status_code == 201

        with app.app_context():
            order = Order.query.filter_by(order_id=response.json["order_id"]).one()
            assert order.phone == "+2348031234567"      # one canonical format
            assert order.delivery_notes == "Call on arrival"  # trimmed
            assert order.address_line2 is None              # optional, not given

    def test_receipt_includes_delivery_and_lines(self, client, cart_with_item):
        order_id = checkout(client).json["order_id"]
        receipt = client.get(f"/api/purchases/order/{order_id}").json
        assert receipt["delivery"]["city"] == "Ikeja"
        assert receipt["delivery"]["phone"] == "+2348031234567"
        assert [l["quantity"] for l in receipt["lines"]] == [2]
        assert receipt["status"] == "pending"

    def test_admin_order_list_includes_delivery(self, client, app, cart_with_item):
        checkout(client)
        order = admin_client(app).get("/api/admin/orders").json["orders"][0]
        assert order["delivery"]["recipient_name"] == "Ada Obi"
        assert order["delivery"]["state"] == "Lagos"

    def test_other_customers_cannot_see_the_address(self, client, app, cart_with_item):
        order_id = checkout(client).json["order_id"]
        snooper = app.test_client()
        register_and_login(snooper, email="snooper@example.com")
        assert snooper.get(f"/api/purchases/order/{order_id}").status_code == 404


class TestDeliveryOptions:
    def test_states_list_and_prefill_from_last_order(self, client, app, cart_with_item):
        first = client.get("/api/purchases/delivery-options").json
        assert len(first["states"]) == 37 and "Federal Capital Territory" in first["states"]
        assert first["last_delivery"] is None    # no orders yet

        checkout(client, {**VALID_DELIVERY, "city": "Yaba"})
        client.post("/api/cart/add", json={"item_id": cart_with_item, "quantity": 1})
        checkout(client, {**VALID_DELIVERY, "city": "Lekki"})

        # The MOST RECENT order's address pre-fills the next checkout.
        assert client.get("/api/purchases/delivery-options").json["last_delivery"]["city"] == "Lekki"

    def test_prefill_is_per_customer(self, client, app, cart_with_item):
        checkout(client)
        other = app.test_client()
        register_and_login(other, email="newcustomer@example.com")
        assert other.get("/api/purchases/delivery-options").json["last_delivery"] is None
