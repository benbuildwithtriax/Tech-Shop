from app.models.item import Item
from tests.conftest import register_and_login, make_item, checkout


class TestCart:
    def test_add_to_cart_success(self, client, app):
        item_id = make_item(app, stock=10)
        register_and_login(client, "shopper@example.com")

        response = client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
        assert response.status_code == 201
        assert response.json["cart_item"]["quantity"] == 2

    def test_add_to_cart_exceeds_stock_rejected(self, client, app):
        item_id = make_item(app, stock=2)
        register_and_login(client, "shopper2@example.com")

        response = client.post("/api/cart/add", json={"item_id": item_id, "quantity": 5})
        assert response.status_code == 400

    def test_add_to_cart_twice_merges_into_one_row(self, client, app):
        item_id = make_item(app, stock=10)
        register_and_login(client, "shopper3@example.com")

        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 3})

        cart = client.get("/api/cart").json
        assert len(cart) == 1
        assert cart[0]["quantity"] == 5

    def test_add_nonexistent_item_rejected(self, client):
        register_and_login(client, "shopper4@example.com")
        response = client.post("/api/cart/add", json={"item_id": 999999, "quantity": 1})
        assert response.status_code == 404

    def test_cannot_see_another_users_cart(self, client, app):
        item_id = make_item(app, stock=10)

        register_and_login(client, "owner@example.com")
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1})
        client.post("/api/auth/logout")

        register_and_login(client, "other@example.com")
        cart = client.get("/api/cart").json
        assert cart == []


class TestCheckout:
    def test_checkout_empty_cart_rejected(self, client):
        register_and_login(client, "empty@example.com")
        response = checkout(client)
        assert response.status_code == 400

    def test_checkout_creates_order_and_decrements_stock(self, client, app):
        item_id = make_item(app, name="Widget", price=500, stock=10)
        register_and_login(client, "buyer@example.com")

        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 3})
        response = checkout(client)

        assert response.status_code == 201
        assert response.json["order_id"]
        assert len(response.json["purchases"]) == 1
        assert response.json["purchases"][0]["quantity"] == 3
        assert response.json["purchases"][0]["price_at_purchase"] == 500

        with app.app_context():
            from app.extensions import db as _db
            refreshed = _db.session.get(Item, item_id)
            assert refreshed.stock == 7

    def test_checkout_clears_the_cart(self, client, app):
        item_id = make_item(app, stock=10)
        register_and_login(client, "clearcart@example.com")

        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1})
        checkout(client)

        assert client.get("/api/cart").json == []

    def test_checkout_fails_cleanly_when_stock_runs_out_between_add_and_checkout(self, client, app):
        # Simulates the race the TOCTOU fix guards against: quantity was
        # valid when added to cart, but stock dropped to 0 before checkout
        # (e.g. another purchase beat this one to it).
        item_id = make_item(app, stock=5)
        register_and_login(client, "raced@example.com")
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 5})

        with app.app_context():
            from app.extensions import db as _db
            item = _db.session.get(Item, item_id)
            item.stock = 0
            _db.session.commit()

        response = checkout(client)
        assert response.status_code == 400

        # Cart should NOT have been cleared on a failed checkout, and
        # stock should not have gone negative.
        assert len(client.get("/api/cart").json) == 1
        with app.app_context():
            from app.extensions import db as _db
            assert _db.session.get(Item, item_id).stock == 0

    def test_multi_item_checkout_shares_one_order_id(self, client, app):
        item_a = make_item(app, name="A", price=100, stock=10)
        item_b = make_item(app, name="B", price=200, stock=10)
        register_and_login(client, "multi@example.com")

        client.post("/api/cart/add", json={"item_id": item_a, "quantity": 1})
        client.post("/api/cart/add", json={"item_id": item_b, "quantity": 1})

        response = checkout(client)
        assert response.status_code == 201
        purchases = response.json["purchases"]
        assert len(purchases) == 2
        assert purchases[0]["order_id"] == purchases[1]["order_id"]


class TestOrderOwnership:
    def test_user_can_view_own_order(self, client, app):
        item_id = make_item(app, stock=10)
        register_and_login(client, "orderowner@example.com")
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1})
        checkout_response = checkout(client)
        order_id = checkout_response.json["order_id"]

        response = client.get(f"/api/purchases/order/{order_id}")
        assert response.status_code == 200

    def test_user_cannot_view_another_users_order(self, client, app):
        item_id = make_item(app, stock=10)

        register_and_login(client, "orderowner2@example.com")
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1})
        checkout_response = checkout(client)
        order_id = checkout_response.json["order_id"]
        client.post("/api/auth/logout")

        register_and_login(client, "snooper@example.com")
        response = client.get(f"/api/purchases/order/{order_id}")
        assert response.status_code == 404