import pytest

from app.extensions import db as _db
from app.models.item import Item
from tests.conftest import admin_client, make_item


def _create(admin, **fields):
    body = {"name": "Laptop", "stock": 5, **fields}
    return admin.post("/api/admin/items", json=body)


class TestPriceIsWholeNaira:
    def test_whole_naira_accepted_and_stored_as_int(self, app):
        response = _create(admin_client(app), price=12500)
        assert response.status_code == 201
        assert response.json["item"]["price"] == 12500

        with app.app_context():
            stored = _db.session.get(Item, response.json["item"]["id"]).price
            assert stored == 12500 and isinstance(stored, int)

    @pytest.mark.parametrize("bad_price", [
        19.99,      # kobo: used to slip into the Integer column as a REAL
        12500.0,    # integral float: strict=True still wants a JSON integer
        "12500",    # numeric string: no silent coercion
        0,          # below the ₦1 minimum
        -500,
        None,
        True,       # JSON true is not a price (bool is an int subclass in Python)
    ])
    def test_non_whole_or_non_positive_price_rejected(self, app, bad_price):
        response = _create(admin_client(app), price=bad_price)
        assert response.status_code == 400
        assert "price" in response.json["errors"]

    def test_update_with_kobo_rejected_and_price_unchanged(self, app):
        item_id = make_item(app, price=1000)
        response = admin_client(app).put(f"/api/admin/items/{item_id}", json={"price": 999.5})
        assert response.status_code == 400

        with app.app_context():
            assert _db.session.get(Item, item_id).price == 1000


class TestStockIsWholeNumber:
    @pytest.mark.parametrize("bad_stock", [2.5, "5", -1])
    def test_non_whole_or_negative_stock_rejected(self, app, bad_stock):
        response = _create(admin_client(app), price=1000, stock=bad_stock)
        assert response.status_code == 400
        assert "stock" in response.json["errors"]
