from tests.conftest import register_and_login, make_item


class TestWishlist:
    def test_add_and_list(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "wishA@example.com")

        response = client.post(f"/api/wishlist/{item_id}")
        assert response.status_code == 201

        response = client.get("/api/wishlist")
        assert response.status_code == 200
        assert len(response.json) == 1
        assert response.json[0]["item_id"] == item_id

    def test_adding_twice_is_idempotent(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "wishB@example.com")

        client.post(f"/api/wishlist/{item_id}")
        response = client.post(f"/api/wishlist/{item_id}")
        assert response.status_code == 200  # not an error — confirms it's already there

        response = client.get("/api/wishlist")
        assert len(response.json) == 1

    def test_remove(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "wishC@example.com")

        client.post(f"/api/wishlist/{item_id}")
        response = client.delete(f"/api/wishlist/{item_id}")
        assert response.status_code == 200

        response = client.get("/api/wishlist")
        assert len(response.json) == 0

    def test_removing_nonexistent_entry_404s(self, client):
        register_and_login(client, "wishD@example.com")
        response = client.delete("/api/wishlist/999999")
        assert response.status_code == 404

    def test_add_nonexistent_item_404s(self, client):
        register_and_login(client, "wishE@example.com")
        response = client.post("/api/wishlist/999999")
        assert response.status_code == 404

    def test_wishlist_is_scoped_per_user(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "wishF@example.com")
        client.post(f"/api/wishlist/{item_id}")
        client.post("/api/auth/logout")

        register_and_login(client, "wishG@example.com")
        response = client.get("/api/wishlist")
        assert response.status_code == 200
        assert len(response.json) == 0