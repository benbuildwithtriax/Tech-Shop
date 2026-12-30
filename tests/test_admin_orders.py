from tests.conftest import register_and_login, admin_client, make_item, checkout


def _checkout(client, *item_qtys):
    """Puts (item_id, qty) pairs in the cart and checks out as ONE order."""
    for item_id, qty in item_qtys:
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": qty})
    return checkout(client).json["order_id"]


class TestOrdersAreGrouped:
    def test_one_entry_per_order_with_its_lines(self, client, app):
        register_and_login(client)
        a = make_item(app, name="A", price=100, stock=10)
        b = make_item(app, name="B", price=250, stock=10)
        order_id = _checkout(client, (a, 2), (b, 1))

        data = admin_client(app).get("/api/admin/orders").json
        assert data["total"] == 1
        order = data["orders"][0]
        assert order["order_id"] == order_id
        assert order["status"] == "pending"
        assert order["buyer_email"] == "customer@example.com"
        assert order["total"] == 2 * 100 + 250
        assert sorted((l["item_name"], l["quantity"]) for l in order["lines"]) == [("A", 2), ("B", 1)]

    def test_timestamps_are_timezone_aware(self, client, app):
        # Regression: naive ISO strings were read by browsers as local
        # time, shifting every admin timestamp by the UTC offset.
        register_and_login(client)
        _checkout(client, (make_item(app), 1))
        placed_at = admin_client(app).get("/api/admin/orders").json["orders"][0]["placed_at"]
        assert placed_at.endswith("+00:00")


class TestPagination:
    def test_pages_by_order_and_never_splits_one(self, client, app):
        # 3 orders of 3 lines each = 9 Purchase rows. Paging by ROWS with
        # per_page=2 would split orders across pages; paging by ORDER
        # must give 2 whole orders, then 1.
        register_and_login(client)
        items = [make_item(app, name=f"I{i}", stock=50) for i in range(3)]
        order_ids = [_checkout(client, *[(i, 1) for i in items]) for _ in range(3)]

        admin = admin_client(app)
        page1 = admin.get("/api/admin/orders?per_page=2&page=1").json
        page2 = admin.get("/api/admin/orders?per_page=2&page=2").json

        assert page1["total"] == 3 and page1["total_pages"] == 2
        assert all(len(o["lines"]) == 3 for o in page1["orders"] + page2["orders"])

        # Newest first, and every order appears exactly once across pages.
        seen = [o["order_id"] for o in page1["orders"] + page2["orders"]]
        assert seen == list(reversed(order_ids))

    def test_page_past_the_end_is_empty_not_an_error(self, app):
        data = admin_client(app).get("/api/admin/orders?page=99").json
        assert data["orders"] == [] and data["total"] == 0


class TestStatusFilter:
    def test_filter_shows_only_matching_orders(self, client, app):
        register_and_login(client)
        item = make_item(app, stock=50)
        keep = _checkout(client, (item, 1))
        cancel = _checkout(client, (item, 1))

        admin = admin_client(app)
        admin.patch(f"/api/admin/orders/{cancel}/status", json={"status": "cancelled"})

        pending = admin.get("/api/admin/orders?status=pending").json
        cancelled = admin.get("/api/admin/orders?status=cancelled").json
        assert [o["order_id"] for o in pending["orders"]] == [keep]
        assert [o["order_id"] for o in cancelled["orders"]] == [cancel]
        assert pending["total"] == 1

    def test_unknown_status_filter_rejected(self, app):
        assert admin_client(app).get("/api/admin/orders?status=returned").status_code == 400

    def test_customers_cannot_list_orders(self, client):
        register_and_login(client)
        assert client.get("/api/admin/orders").status_code == 403
