"""Admin features: dashboard and analytics figures, customers,
inventory and its ledger, promo codes, settings, categories and brands."""
from app.extensions import db
from app.models.item import Item
from app.models.stock_movement import StockMovement
from tests.conftest import admin_client, checkout, make_item, register_and_login


def _sale(client, app, price=10000, quantity=1, email="buyer@example.com", name="Widget"):
    """A paid order for one product. Returns (order_id, item_id)."""
    item_id = make_item(app, name=name, price=price, stock=20)
    register_and_login(client, email=email)
    client.post("/api/cart/add", json={"item_id": item_id, "quantity": quantity})
    return checkout(client).json["order_id"], item_id


class TestDashboard:
    def test_figures_come_from_real_orders(self, client, app):
        order_id, _ = _sale(client, app, price=10000, quantity=3)
        data = admin_client(app).get("/api/admin/dashboard").json
        assert data["current"]["revenue"] == 30000
        assert data["current"]["orders"] == 1
        assert data["current"]["average_order_value"] == 30000
        assert data["current"]["units_sold"] == 3
        assert data["lifetime"] == {"customers": 1, "products": 1}
        assert data["pipeline"]["to_ship"] == 1
        assert sum(day["revenue"] for day in data["series"]) == 30000
        assert len(data["series"]) == 30                      # every day present, zeros included
        assert data["recent_orders"][0]["order_id"] == order_id
        assert data["top_products"][0]["units"] == 3
        assert data["change"]["revenue"] is None              # nothing to compare with yet

    def test_unpaid_and_cancelled_orders_are_not_revenue(self, client, app):
        item_id = make_item(app, price=5000)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": item_id})
        checkout(client, pay=False)                           # never paid
        admin = admin_client(app)
        assert admin.get("/api/admin/dashboard").json["current"]["revenue"] == 0

        client.post("/api/cart/add", json={"item_id": item_id})
        paid = checkout(client).json["order_id"]
        assert admin.get("/api/admin/dashboard").json["current"]["revenue"] == 5000
        admin.patch(f"/api/admin/orders/{paid}/status", json={"status": "cancelled"})
        assert admin.get("/api/admin/dashboard").json["current"]["revenue"] == 0

    def test_analytics_range_and_breakdowns(self, client, app):
        _sale(client, app, price=8000, quantity=2)
        admin = admin_client(app)
        report = admin.get("/api/admin/analytics").json
        assert report["range"]["days"] == 30
        assert report["by_category"] == [{"category": "Uncategorized", "revenue": 16000, "units": 2}]
        assert report["by_state"][0] == {"state": "Lagos", "revenue": 16000, "orders": 1}
        # A range in the past has no sales; a nonsense range falls back safely.
        past = admin.get("/api/admin/analytics?from=2020-01-01&to=2020-01-31").json
        assert past["current"]["revenue"] == 0 and past["range"]["days"] == 31
        assert admin.get("/api/admin/analytics?from=garbage&to=2020-13-45").status_code == 200

    def test_customers_cannot_see_reports(self, client):
        register_and_login(client)
        for path in ("dashboard", "analytics", "customers", "inventory", "coupons", "settings", "subscribers"):
            assert client.get(f"/api/admin/{path}").status_code == 403


class TestCustomers:
    def test_directory_shows_orders_and_spend(self, client, app):
        _sale(client, app, price=12000, quantity=2)
        admin = admin_client(app)
        listing = admin.get("/api/admin/customers").json
        assert listing["total"] == 1                          # the admin isn't a customer
        row = listing["customers"][0]
        assert (row["email"], row["orders"], row["total_spent"]) == ("buyer@example.com", 1, 24000)

        detail = admin.get(f"/api/admin/customers/{row['id']}").json
        assert detail["order_history"][0]["total"] == 24000
        assert detail["last_delivery"]["city"] == "Ikeja"
        assert admin.get("/api/admin/customers?q=nobody").json["total"] == 0
        assert admin.get("/api/admin/customers/99999").status_code == 404


class TestInventory:
    def test_adjustment_changes_stock_and_writes_the_ledger(self, app):
        admin = admin_client(app)
        item_id = make_item(app, stock=4)
        response = admin.post("/api/admin/inventory/adjust", json={
            "item_id": item_id, "delta": 6, "reason": "restock", "note": "Supplier delivery"})
        assert response.status_code == 200 and response.json["stock"] == 10
        movement = admin.get(f"/api/admin/inventory/movements?item_id={item_id}").json["movements"][0]
        assert (movement["delta"], movement["stock_after"], movement["reason"], movement["note"]) == (
            6, 10, "restock", "Supplier delivery")
        assert movement["actor"] is not None

    def test_stock_cannot_go_below_zero(self, app):
        admin = admin_client(app)
        item_id = make_item(app, stock=2)
        response = admin.post("/api/admin/inventory/adjust", json={"item_id": item_id, "delta": -3, "reason": "damaged"})
        assert response.status_code == 400
        with app.app_context():
            assert db.session.get(Item, item_id).stock == 2
            assert StockMovement.query.count() == 0

    def test_sales_and_cancellations_appear_in_the_ledger(self, client, app):
        order_id, item_id = _sale(client, app, quantity=2)
        admin = admin_client(app)
        admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "cancelled"})
        reasons = [(m["reason"], m["delta"], m["order_id"]) for m in
                   admin.get(f"/api/admin/inventory/movements?item_id={item_id}").json["movements"]]
        assert reasons == [("release", 2, order_id), ("sale", -2, order_id)]

    def test_editing_stock_on_the_product_form_is_recorded(self, app):
        admin = admin_client(app)
        item_id = admin.post("/api/admin/items", json={"name": "Hub", "price": 100, "stock": 5}).json["item"]["id"]
        admin.put(f"/api/admin/items/{item_id}", json={"stock": 8})
        reasons = [(m["reason"], m["delta"]) for m in
                   admin.get(f"/api/admin/inventory/movements?item_id={item_id}").json["movements"]]
        assert reasons == [("correction", 3), ("initial", 5)]

    def test_low_and_out_filters_follow_the_threshold_setting(self, app):
        admin = admin_client(app)
        make_item(app, name="Plenty", stock=50); make_item(app, name="Few", stock=3); make_item(app, name="None", stock=0)
        names = lambda state: [i["name"] for i in admin.get(f"/api/admin/inventory?state={state}").json["items"]]
        assert names("low") == ["Few"] and names("out") == ["None"]
        admin.put("/api/admin/settings", json={"low_stock_threshold": 60})
        assert set(names("low")) == {"Few", "Plenty"}


class TestOrderFulfilment:
    def test_ship_with_tracking_then_deliver(self, client, app):
        order_id, _ = _sale(client, app)
        admin = admin_client(app)
        shipped = admin.patch(f"/api/admin/orders/{order_id}/status",
                              json={"status": "shipped", "carrier": "GIG", "tracking_number": "TRK123"})
        assert shipped.status_code == 200
        receipt = client.get(f"/api/purchases/order/{order_id}").json
        assert (receipt["status"], receipt["status_label"], receipt["tracking_number"]) == ("shipped", "Shipped", "TRK123")
        assert receipt["shipped_at"] is not None

        # Shipped orders can be delivered but no longer cancelled.
        assert admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "cancelled"}).status_code == 400
        assert admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "fulfilled"}).status_code == 200
        assert admin.get(f"/api/admin/orders/{order_id}").json["delivered_at"] is not None

    def test_unpaid_order_cannot_ship(self, client, app):
        item_id = make_item(app)
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": item_id})
        order_id = checkout(client, pay=False).json["order_id"]
        assert admin_client(app).patch(f"/api/admin/orders/{order_id}/status", json={"status": "shipped"}).status_code == 409

    def test_order_search(self, client, app):
        order_id, _ = _sale(client, app)
        admin = admin_client(app)
        assert admin.get(f"/api/admin/orders?q={order_id[:8]}").json["total"] == 1
        assert admin.get("/api/admin/orders?q=buyer@").json["total"] == 1
        assert admin.get("/api/admin/orders?q=zzz").json["total"] == 0


class TestPromoCodeAdmin:
    def test_create_update_delete(self, app):
        admin = admin_client(app)
        created = admin.post("/api/admin/coupons", json={"code": "spring", "kind": "percent", "value": 15})
        assert created.status_code == 201 and created.json["coupon"]["code"] == "SPRING"
        assert admin.post("/api/admin/coupons", json={"code": "SPRING", "kind": "fixed", "value": 5}).status_code == 409
        coupon_id = created.json["coupon"]["id"]
        updated = admin.put(f"/api/admin/coupons/{coupon_id}",
                            json={"code": "SPRING", "kind": "percent", "value": 20, "is_active": False})
        assert updated.json["coupon"]["value"] == 20 and updated.json["coupon"]["is_active"] is False
        assert admin.delete(f"/api/admin/coupons/{coupon_id}").status_code == 200
        assert admin.get("/api/admin/coupons").json == []

    def test_validation(self, app):
        admin = admin_client(app)
        assert admin.post("/api/admin/coupons", json={"code": "X", "kind": "percent", "value": 10}).status_code == 400
        assert admin.post("/api/admin/coupons", json={"code": "OVER", "kind": "percent", "value": 101}).status_code == 400


class TestSettings:
    def test_saved_settings_change_what_customers_are_charged(self, client, app):
        admin = admin_client(app)
        saved = admin.put("/api/admin/settings", json={"shipping_standard_fee": 1500, "announcement": "Hello"})
        assert saved.status_code == 200 and saved.json["settings"]["shipping_standard_fee"] == 1500
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app, price=2000)})
        assert client.post("/api/cart/quote", json={}).json["shipping"] == 1500

    def test_bad_values_and_unknown_keys_are_refused(self, app):
        admin = admin_client(app)
        response = admin.put("/api/admin/settings", json={"shipping_standard_fee": -1, "made_up": 1,
                                                          "announcement": "x" * 500})
        assert response.status_code == 400
        assert set(response.json["errors"]) == {"shipping_standard_fee", "made_up", "announcement"}


class TestCategoriesAndBrands:
    def test_rename_and_delete_rules(self, app):
        admin = admin_client(app)
        category = admin.post("/api/admin/categories", json={"name": "Audio"}).json["category"]
        assert category["slug"] == "audio"
        brand = admin.post("/api/admin/brands", json={"name": "Acme"}).json["brand"]
        assert admin.post("/api/admin/brands", json={"name": "acme"}).status_code == 409

        item = admin.post("/api/admin/items", json={"name": "Speaker", "price": 100, "category_id": category["id"],
                                                    "brand_id": brand["id"]}).json["item"]
        assert (item["category_slug"], item["brand_name"]) == ("audio", "Acme")
        # In use: can't be deleted out from under its products.
        assert admin.delete(f"/api/admin/categories/{category['id']}").status_code == 409
        renamed = admin.put(f"/api/admin/categories/{category['id']}", json={"name": "Sound"}).json["category"]
        assert renamed["slug"] == "sound"

        admin.put(f"/api/admin/items/{item['id']}", json={"category_id": None, "brand_id": None})
        assert admin.delete(f"/api/admin/categories/{category['id']}").status_code == 200
        assert admin.delete(f"/api/admin/brands/{brand['id']}").status_code == 200

    def test_unknown_category_or_brand_is_a_400_not_a_500(self, app):
        admin = admin_client(app)
        assert admin.post("/api/admin/items", json={"name": "X", "price": 5, "category_id": 999}).status_code == 400
        assert admin.post("/api/admin/items", json={"name": "X", "price": 5, "brand_id": 999}).status_code == 400


class TestSalePricing:
    def test_original_price_must_be_higher(self, app):
        admin = admin_client(app)
        assert admin.post("/api/admin/items", json={"name": "X", "price": 500, "compare_at_price": 400}).status_code == 400
        item = admin.post("/api/admin/items", json={"name": "X", "price": 500, "compare_at_price": 800}).json["item"]
        assert (item["compare_at_price"], item["discount_percent"]) == (800, 38)
        # Raising the price past the original ends the sale instead of showing a negative saving.
        updated = admin.put(f"/api/admin/items/{item['id']}", json={"price": 900}).json["item"]
        assert updated["compare_at_price"] is None and updated["discount_percent"] == 0


class TestNewsletter:
    def test_subscribe_is_idempotent_and_listed_for_admins(self, client, app):
        assert client.post("/api/newsletter", json={"email": "Reader@Example.com"}).status_code == 200
        assert client.post("/api/newsletter", json={"email": "reader@example.com"}).status_code == 200
        assert client.post("/api/newsletter", json={"email": "not-an-email"}).status_code == 400
        listing = admin_client(app).get("/api/admin/subscribers").json
        assert [s["email"] for s in listing["subscribers"]] == ["reader@example.com"]
