import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db as _db
from tests.conftest import register_and_login, admin_client, make_item, make_purchase




class TestDeletingItemWithoutHistory:
    def test_item_is_hard_deleted(self, client, app):
        item_id = make_item(app)
        admin = admin_client(app)

        response = admin.delete(f"/api/admin/items/{item_id}")
        assert response.status_code == 200
        assert response.json["message"] == "Item deleted."

        from app.models.item import Item
        with app.app_context():
            assert _db.session.get(Item, item_id) is None

    def test_wishlist_still_loads_after_wishlisted_item_is_deleted(self, client, app):
        # Regression: GET /wishlist used to 500 here, because the
        # wishlist row survived and to_dict() read .name off None.
        register_and_login(client)
        item_id = make_item(app)
        client.post(f"/api/wishlist/{item_id}")

        admin_client(app).delete(f"/api/admin/items/{item_id}")

        response = client.get("/api/wishlist")
        assert response.status_code == 200
        assert response.json == []

    def test_cart_is_cleared(self, client, app):
        register_and_login(client)
        item_id = make_item(app)
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 1})

        admin_client(app).delete(f"/api/admin/items/{item_id}")

        assert client.get("/api/cart").json == []


class TestDeletingItemWithHistory:
    @pytest.fixture
    def bought_and_reviewed(self, client, app):
        """A customer who bought the item, reviewed it, liked their own
        review, and also has it wishlisted. Returns (item_id, review_id)."""
        login = register_and_login(client)
        item_id = make_item(app)
        make_purchase(app, login.json["user"]["id"], item_id)
        review = client.post(f"/api/items/{item_id}/reviews", json={"rating": 5, "comment": "Great"})
        review_id = review.json["review"]["id"]
        client.post(f"/api/reviews/{review_id}/like")
        client.post(f"/api/wishlist/{item_id}")
        return item_id, review_id

    def test_item_is_archived_not_deleted(self, client, app, bought_and_reviewed):
        item_id, _ = bought_and_reviewed

        response = admin_client(app).delete(f"/api/admin/items/{item_id}")
        assert response.status_code == 200
        assert "archived" in response.json["message"].lower()

        from app.models.item import Item
        with app.app_context():
            item = _db.session.get(Item, item_id)
            assert item is not None          # row kept for history
            assert item.is_active is False
            assert item.archived_at is not None

    def test_archived_item_disappears_from_shop(self, client, app, bought_and_reviewed):
        item_id, _ = bought_and_reviewed
        admin_client(app).delete(f"/api/admin/items/{item_id}")

        assert all(i["id"] != item_id for i in client.get("/api/items").json)
        assert client.get(f"/api/items/{item_id}").status_code == 404
        assert client.post("/api/cart/add", json={"item_id": item_id}).status_code == 404
        assert client.post(f"/api/wishlist/{item_id}").status_code == 404

    def test_history_survives_archiving(self, client, app, bought_and_reviewed):
        item_id, review_id = bought_and_reviewed
        admin_client(app).delete(f"/api/admin/items/{item_id}")

        # The customer's order history is untouched...
        history = client.get("/api/purchases/history").json
        assert [p["item_id"] for p in history] == [item_id]

        # ...the review and its like still exist in the database...
        from app.models.review import Review
        from app.models.review_like import ReviewLike
        with app.app_context():
            assert _db.session.get(Review, review_id) is not None
            assert ReviewLike.query.filter_by(review_id=review_id).count() == 1

        # ...and the wishlist was cleared, not left dangling.
        assert client.get("/api/wishlist").json == []

    def test_archived_item_cannot_be_deleted_twice(self, client, app, bought_and_reviewed):
        item_id, _ = bought_and_reviewed
        admin = admin_client(app)
        admin.delete(f"/api/admin/items/{item_id}")
        assert admin.delete(f"/api/admin/items/{item_id}").status_code == 404


class TestForeignKeysEnforced:
    def test_database_rejects_dangling_reference(self, app, db):
        # Proves PRAGMA foreign_keys=ON is active: SQLite would accept
        # this silently without it.
        from app.models.cart_item import CartItem
        missing_id = 999_999  # no such user or item
        db.session.add(CartItem(user_id=missing_id, item_id=missing_id, quantity=1))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
