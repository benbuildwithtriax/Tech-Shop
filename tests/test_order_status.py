import pytest
from sqlalchemy import text

from app.extensions import db as _db
from app.models.item import Item
from app.models.purchase import Purchase
from app.services.orders import change_order_status, OrderError
from tests.conftest import register_and_login, admin_client, make_item, checkout


@pytest.fixture
def order(client, app):
    """A customer checks out 3 units of a 10-stock item through the real
    cart/checkout flow, so the order has a genuine order_id and stock
    is 7. Returns (order_id, item_id)."""
    register_and_login(client)
    item_id = make_item(app, stock=10)
    client.post("/api/cart/add", json={"item_id": item_id, "quantity": 3})
    order_id = checkout(client).json["order_id"]
    return order_id, item_id


def _stock(app, item_id):
    with app.app_context():
        return _db.session.get(Item, item_id).stock


def _set_status(admin, order_id, status):
    return admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": status})


class TestAllowedTransitions:
    def test_pending_to_fulfilled(self, app, order):
        order_id, item_id = order
        response = _set_status(admin_client(app), order_id, "fulfilled")
        assert response.status_code == 200
        assert response.json["status"] == "fulfilled"
        assert _stock(app, item_id) == 7  # fulfilling never touches stock

    def test_pending_to_cancelled_restocks(self, app, order):
        order_id, item_id = order
        assert _set_status(admin_client(app), order_id, "cancelled").status_code == 200
        assert _stock(app, item_id) == 10  # the 3 units went back on the shelf


class TestForbiddenTransitions:
    def test_cancelled_order_cannot_be_reopened(self, app, order):
        # Regression: this used to succeed WITHOUT taking the restocked
        # units back out, so the same units could be sold twice.
        order_id, item_id = order
        admin = admin_client(app)
        _set_status(admin, order_id, "cancelled")

        for status in ("pending", "fulfilled"):
            response = _set_status(admin, order_id, status)
            assert response.status_code == 400
        assert _stock(app, item_id) == 10  # unchanged since the cancel

    def test_fulfilled_order_cannot_be_cancelled(self, app, order):
        # Restocking goods that were already handed over would add
        # stock that doesn't physically exist.
        order_id, item_id = order
        admin = admin_client(app)
        _set_status(admin, order_id, "fulfilled")

        assert _set_status(admin, order_id, "cancelled").status_code == 400
        assert _stock(app, item_id) == 7

    def test_cancelling_twice_restocks_once(self, app, order):
        order_id, item_id = order
        admin = admin_client(app)
        _set_status(admin, order_id, "cancelled")
        assert _set_status(admin, order_id, "cancelled").status_code == 400
        assert _stock(app, item_id) == 10

    def test_unknown_status_rejected(self, app, order):
        order_id, _ = order
        assert _set_status(admin_client(app), order_id, "returned").status_code == 400

    def test_unknown_order_404s(self, app):
        assert _set_status(admin_client(app), "no-such-order", "fulfilled").status_code == 404

    def test_customer_cannot_change_status(self, client, order):
        order_id, _ = order
        assert _set_status(client, order_id, "cancelled").status_code == 403


class TestConcurrentChange:
    def test_stale_read_does_not_restock(self, app, order):
        """Simulates two admins cancelling at the same moment. This
        session reads the order while it's still "pending", then another
        request cancels it underneath. The compare-and-set UPDATE must
        notice and refuse, rather than restocking a second time."""
        order_id, item_id = order
        with app.app_context():
            # Load the lines into this session's identity map as "pending".
            # Kept in a variable on purpose: the identity map holds objects
            # weakly, so without a live reference they'd be garbage
            # collected and simply re-read fresh, and nothing would be stale.
            stale_lines = Purchase.query.filter_by(order_id=order_id).all()
            assert {p.status for p in stale_lines} == {"pending"}

            # "Another admin" cancels it on a SEPARATE connection and
            # commits, just like a second real request would. The objects
            # above stay stale, because SQLAlchemy doesn't overwrite
            # already-loaded objects on a later plain query.
            with _db.engine.begin() as other_admin:
                other_admin.execute(
                    text("UPDATE purchases SET status = 'cancelled' WHERE order_id = :o"),
                    {"o": order_id},
                )
                other_admin.execute(
                    text("UPDATE items SET stock = stock + 3 WHERE id = :i"), {"i": item_id},
                )

            with pytest.raises(OrderError) as exc:
                change_order_status(order_id, "cancelled")
            assert exc.value.status_code == 409
            _db.session.rollback()

        # Stock restored once (by the "other admin") — not twice.
        assert _stock(app, item_id) == 10


class TestStatsExcludeCancelled:
    def test_revenue_ignores_cancelled_orders(self, client, app):
        register_and_login(client)
        item_id = make_item(app, price=1000, stock=10)

        # Two separate orders: 2 units (kept) and 3 units (cancelled).
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
        checkout(client)
        client.post("/api/cart/add", json={"item_id": item_id, "quantity": 3})
        cancelled_order = checkout(client).json["order_id"]

        admin = admin_client(app)
        _set_status(admin, cancelled_order, "cancelled")

        stats = admin.get("/api/admin/stats").json
        assert stats["total_revenue"] == 2000
        assert stats["total_units_sold"] == 2
        assert stats["total_transactions"] == 1
