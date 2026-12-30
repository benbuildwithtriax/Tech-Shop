from tests.conftest import register_and_login, make_admin, make_item, make_purchase


class TestReviewCreation:
    def test_cannot_review_without_purchase(self, client, app):
        item_id = make_item(app)
        register_and_login(client, "noreview@example.com")
        response = client.post(f"/api/items/{item_id}/reviews", json={"rating": 5, "comment": "Great!"})
        assert response.status_code == 403

    def test_can_review_after_purchase(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "buyer@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)

        response = client.post(f"/api/items/{item_id}/reviews", json={"rating": 4, "comment": "Solid."})
        assert response.status_code == 201
        assert response.json["review"]["rating"] == 4

    def test_cannot_review_same_item_twice(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "twice@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)

        client.post(f"/api/items/{item_id}/reviews", json={"rating": 5})
        response = client.post(f"/api/items/{item_id}/reviews", json={"rating": 3})
        assert response.status_code == 409

    def test_rating_out_of_range_rejected(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "outofrange@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)

        response = client.post(f"/api/items/{item_id}/reviews", json={"rating": 6})
        assert response.status_code == 400

    def test_review_on_nonexistent_item_rejected(self, client):
        register_and_login(client, "ghostitem@example.com")
        response = client.post("/api/items/999999/reviews", json={"rating": 5})
        assert response.status_code == 404


class TestReviewListing:
    def test_get_reviews_includes_average_and_count(self, client, app):
        item_id = make_item(app)

        login_a = register_and_login(client, "revA@example.com")
        make_purchase(app, login_a.json["user"]["id"], item_id)
        client.post(f"/api/items/{item_id}/reviews", json={"rating": 5})
        client.post("/api/auth/logout")

        login_b = register_and_login(client, "revB@example.com")
        make_purchase(app, login_b.json["user"]["id"], item_id)
        client.post(f"/api/items/{item_id}/reviews", json={"rating": 3})

        response = client.get(f"/api/items/{item_id}/reviews")
        assert response.status_code == 200
        assert response.json["review_count"] == 2
        assert response.json["rating_avg"] == 4.0

    def test_item_catalog_reflects_rating(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "catalogrev@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)
        client.post(f"/api/items/{item_id}/reviews", json={"rating": 5})

        response = client.get("/api/items")
        item = next(i for i in response.json if i["id"] == item_id)
        assert item["rating_avg"] == 5.0
        assert item["review_count"] == 1


class TestReviewOwnership:
    def test_cannot_edit_someone_elses_review(self, client, app):
        item_id = make_item(app)
        login_a = register_and_login(client, "ownerA@example.com")
        make_purchase(app, login_a.json["user"]["id"], item_id)
        review_id = client.post(f"/api/items/{item_id}/reviews", json={"rating": 5}).json["review"]["id"]
        client.post("/api/auth/logout")

        register_and_login(client, "ownerB@example.com")
        response = client.put(f"/api/reviews/{review_id}", json={"rating": 1})
        assert response.status_code == 403

    def test_owner_can_edit_own_review(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "editown@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)
        review_id = client.post(f"/api/items/{item_id}/reviews", json={"rating": 2}).json["review"]["id"]

        response = client.put(f"/api/reviews/{review_id}", json={"rating": 5, "comment": "Actually great."})
        assert response.status_code == 200
        assert response.json["review"]["rating"] == 5

    def test_owner_can_delete_own_review(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "deleteown@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)
        review_id = client.post(f"/api/items/{item_id}/reviews", json={"rating": 3}).json["review"]["id"]

        response = client.delete(f"/api/reviews/{review_id}")
        assert response.status_code == 200
        assert client.get(f"/api/items/{item_id}/reviews").json["review_count"] == 0

    def test_admin_can_delete_any_review(self, client, app):
        item_id = make_item(app)
        login_response = register_and_login(client, "modtarget@example.com")
        make_purchase(app, login_response.json["user"]["id"], item_id)
        review_id = client.post(f"/api/items/{item_id}/reviews", json={"rating": 1}).json["review"]["id"]
        client.post("/api/auth/logout")

        email, password = make_admin(app)
        client.post("/api/auth/login", json={"email": email, "password": password})
        response = client.delete(f"/api/reviews/{review_id}")
        assert response.status_code == 200