from datetime import datetime, timezone

from tests.conftest import register_and_login, admin_client, make_item, checkout


def _parse(iso):
    return datetime.fromisoformat(iso)


class TestTimestampsAreTrueUtc:
    def test_order_time_round_trips_as_utc(self, client, app):
        """Regression for PostgreSQL: psycopg converts aware datetimes into
        the SERVER's time zone before storing them in a plain TIMESTAMP
        column. On a server set to Africa/Lagos (UTC+1), every timestamp
        would be stored an hour ahead and then read back as UTC.
        configure_database_engine() pins sessions to UTC; this checks
        the result end to end. (Passes trivially on SQLite.)"""
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app), "quantity": 1})
        before = datetime.now(timezone.utc)
        checkout(client)
        after = datetime.now(timezone.utc)

        placed_at = _parse(admin_client(app).get("/api/admin/orders").json["orders"][0]["placed_at"])
        assert placed_at.utcoffset().total_seconds() == 0
        # Within the checkout window, allowing a little clock slack; an
        # hour-off bug lands far outside this.
        assert (before - placed_at).total_seconds() < 5
        assert (placed_at - after).total_seconds() < 5
