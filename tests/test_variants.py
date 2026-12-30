"""Product options (variants): they carry the stock and may carry their
own price, through the cart, checkout, cancellation and the ledger."""
from app.extensions import db
from app.models.item import Item
from app.models.item_variant import ItemVariant
from app.models.stock_movement import StockMovement
from tests.conftest import admin_client, checkout, make_item, register_and_login


def _with_options(app, admin):
    item_id = make_item(app, name="Phone", price=100000, stock=0)
    response = admin.put(f"/api/admin/items/{item_id}/variants", json={"variants": [
        {"name": "128 GB", "stock": 3},
        {"name": "256 GB", "price": 120000, "stock": 2},
    ]})
    assert response.status_code == 200
    by_name = {v["name"]: v for v in response.json["item"]["variants"]}
    return item_id, by_name["128 GB"]["id"], by_name["256 GB"]["id"]


def _stock(app, variant_id):
    with app.app_context():
        return db.session.get(ItemVariant, variant_id).stock


class TestVariantSetup:
    def test_product_stock_is_the_sum_of_its_options(self, app):
        item_id, _, _ = _with_options(app, admin_client(app))
        with app.app_context():
            assert db.session.get(Item, item_id).stock == 5

    def test_duplicate_option_names_refused(self, app):
        admin = admin_client(app)
        item_id = make_item(app)
        response = admin.put(f"/api/admin/items/{item_id}/variants",
                             json={"variants": [{"name": "Red"}, {"name": "red"}]})
        assert response.status_code == 400

    def test_removed_options_are_retired_not_deleted(self, app):
        admin = admin_client(app)
        item_id, small, large = _with_options(app, admin)
        admin.put(f"/api/admin/items/{item_id}/variants", json={"variants": [{"id": small, "name": "128 GB", "stock": 3}]})
        with app.app_context():
            assert db.session.get(ItemVariant, large).is_active is False
            assert db.session.get(Item, item_id).stock == 3


class TestBuyingAnOption:
    def test_option_is_required(self, client, app):
        item_id, _, _ = _with_options(app, admin_client(app))
        register_and_login(client)
        response = client.post("/api/cart/add", json={"item_id": item_id})
        assert response.status_code == 400 and response.json["code"] == "variant_required"

    def test_option_from_another_product_refused(self, client, app):
        admin = admin_client(app)
        _, small, _ = _with_options(app, admin)
        other = make_item(app, name="Other")
        register_and_login(client)
        assert client.post("/api/cart/add", json={"item_id": other, "variant_id": small}).status_code == 404

    def test_each_option_is_its_own_cart_line_at_its_own_price(self, client, app):
        item_id, small, large = _with_options(app, admin_client(app))
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": item_id, "variant_id": small})
        client.post("/api/cart/add", json={"item_id": item_id, "variant_id": large})
        client.post("/api/cart/add", json={"item_id": item_id, "variant_id": small})   # merges into the first
        cart = client.get("/api/cart").json
        assert [(c["variant_name"], c["quantity"], c["unit_price"]) for c in cart] == [
            ("128 GB", 2, 100000), ("256 GB", 1, 120000)]

    def test_cannot_exceed_the_options_stock(self, client, app):
        item_id, _, large = _with_options(app, admin_client(app))
        register_and_login(client)
        response = client.post("/api/cart/add", json={"item_id": item_id, "variant_id": large, "quantity": 3})
        assert response.status_code == 400 and "Only 2" in response.json["message"]

    def test_checkout_takes_stock_from_the_option_and_records_it(self, client, app):
        admin = admin_client(app)
        item_id, small, large = _with_options(app, admin)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": item_id, "variant_id": large, "quantity": 2})
        response = checkout(client)
        assert response.status_code == 201
        assert response.json["purchases"][0]["variant_name"] == "256 GB"
        assert response.json["purchases"][0]["price_at_purchase"] == 120000
        assert (_stock(app, large), _stock(app, small)) == (0, 3)
        with app.app_context():
            assert db.session.get(Item, item_id).stock == 3
            sale = StockMovement.query.filter_by(reason="sale").one()
            assert (sale.variant_id, sale.delta, sale.stock_after) == (large, -2, 0)

        # Cancelling puts it back on the same option, once.
        admin.patch(f"/api/admin/orders/{response.json['order_id']}/status", json={"status": "cancelled"})
        assert _stock(app, large) == 2
        with app.app_context():
            assert StockMovement.query.filter_by(reason="release").count() == 1
