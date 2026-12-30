import hashlib
import hmac
import json
from datetime import timedelta

import pytest

from app.extensions import db as _db
from app.models.item import Item
from app.models.order import Order
from app.models.purchase import Purchase
from app.services.payments import PaymentError
from app.utils.time import utcnow, as_aware_utc
from tests.conftest import admin_client, checkout, make_item, register_and_login

SECRET = "sk_test_suite_only_key"   # matches PAYSTACK_SECRET_KEY in conftest


@pytest.fixture
def unpaid_order(client, app):
    """A customer checks out 2 × ₦12,500 (stock 10 -> 8) but hasn't paid.
    Returns (order_id, reference, item_id)."""
    register_and_login(client)
    item_id = make_item(app, price=12500, stock=10)
    client.post("/api/cart/add", json={"item_id": item_id, "quantity": 2})
    response = checkout(client, pay=False)
    assert response.status_code == 201
    order_id = response.json["order_id"]
    return order_id, app.extensions["payment_gateway"].reference_for(order_id), item_id


def _order(app, order_id):
    with app.app_context():
        order = Order.query.filter_by(order_id=order_id).one()
        _db.session.expunge(order)
        return order


def _stock(app, item_id):
    with app.app_context():
        return _db.session.get(Item, item_id).stock


def _verify(client, reference):
    return client.post("/api/payments/verify", json={"reference": reference})


def _webhook(client, payload, signature=None):
    body = json.dumps(payload).encode()
    sig = hmac.new(SECRET.encode(), body, hashlib.sha512).hexdigest() if signature is None else signature
    return client.post("/api/payments/webhook", data=body, content_type="application/json",
                       headers={"X-Paystack-Signature": sig})


def _expire(app, order_id):
    """Moves an order's hold into the past, as if 30 minutes had passed."""
    with app.app_context():
        Order.query.filter_by(order_id=order_id).update({Order.expires_at: utcnow() - timedelta(minutes=1)})
        _db.session.commit()


class TestCheckoutStartsPayment:
    def test_order_created_awaiting_payment_with_server_amount(self, client, app, unpaid_order):
        order_id, reference, item_id = unpaid_order
        order = _order(app, order_id)
        assert order.payment_status == "awaiting_payment"
        assert order.amount_kobo == 2 * 12500 * 100       # kobo, from server prices
        hold = (as_aware_utc(order.expires_at) - utcnow()).total_seconds()
        assert 29 * 60 < hold <= 30 * 60                   # the 30-minute hold
        assert _stock(app, item_id) == 8                    # reserved

        sent = app.extensions["payment_gateway"].transactions[reference]
        assert sent["amount"] == 2_500_000 and sent["email"] == "customer@example.com"

    def test_checkout_response_has_paystack_url(self, client, app):
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app), "quantity": 1})
        response = checkout(client, pay=False)
        assert response.json["authorization_url"].startswith("https://checkout.paystack.test/")

    def test_paystack_unreachable_still_creates_payable_order(self, client, app):
        register_and_login(client)
        client.post("/api/cart/add", json={"item_id": make_item(app), "quantity": 1})
        fake = app.extensions["payment_gateway"]
        real_initialize = fake.initialize

        def down(**kwargs):
            raise PaymentError("Couldn't reach Paystack. Please try again in a moment.", 502)
        fake.initialize = down
        response = checkout(client, pay=False)
        assert response.status_code == 502 and response.json["order_id"]   # order exists

        fake.initialize = real_initialize   # Paystack is back: "Pay now" works
        retry = client.post(f"/api/payments/orders/{response.json['order_id']}/pay")
        assert retry.status_code == 200 and retry.json["authorization_url"]


class TestConfirmingPayment:
    def test_successful_payment_marks_order_paid(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        response = _verify(client, reference)
        assert response.status_code == 200 and response.json["payment_status"] == "paid"

        order = _order(app, order_id)
        assert order.paid_at is not None and order.payment_channel == "card"
        assert client.get(f"/api/purchases/order/{order_id}").json["payment_status"] == "paid"

    def test_confirming_twice_is_harmless(self, client, app, unpaid_order):
        _, reference, _ = unpaid_order
        _verify(client, reference)
        _verify(client, reference)
        assert app.extensions["payment_gateway"].verify_calls.count(reference) == 1   # second call short-circuits

    @pytest.mark.parametrize("outcome", [
        {"amount": 100},              # paid ₦1 instead of ₦25,000
        {"currency": "USD"},          # wrong currency
        {"status": "failed"},         # card declined
        {"status": "abandoned"},      # closed the payment page
    ])
    def test_anything_but_exact_success_leaves_order_unpaid(self, client, app, unpaid_order, outcome):
        order_id, reference, _ = unpaid_order
        app.extensions["payment_gateway"].outcomes[reference] = outcome
        _verify(client, reference)
        assert _order(app, order_id).payment_status == "awaiting_payment"

    def test_cannot_verify_someone_elses_payment(self, client, app, unpaid_order):
        _, reference, _ = unpaid_order
        other = app.test_client()
        register_and_login(other, email="other@example.com")
        assert _verify(other, reference).status_code == 404

    def test_pay_now_retry_uses_a_new_reference(self, client, app, unpaid_order):
        order_id, first_ref, _ = unpaid_order
        app.extensions["payment_gateway"].outcomes[first_ref] = {"status": "failed"}
        _verify(client, first_ref)

        retry = client.post(f"/api/payments/orders/{order_id}/pay")
        assert retry.status_code == 200
        second_ref = app.extensions["payment_gateway"].reference_for(order_id)
        assert second_ref != first_ref
        _verify(client, second_ref)
        assert _order(app, order_id).payment_status == "paid"

    def test_paid_order_cannot_be_paid_again(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        assert client.post(f"/api/payments/orders/{order_id}/pay").status_code == 409


class TestWebhook:
    def test_valid_webhook_marks_order_paid(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        anonymous = app.test_client()   # Paystack doesn't log in
        response = _webhook(anonymous, {"event": "charge.success", "data": {"reference": reference}})
        assert response.status_code == 200
        assert _order(app, order_id).payment_status == "paid"

    @pytest.mark.parametrize("signature", ["", "deadbeef"])
    def test_unsigned_or_forged_webhook_rejected(self, client, app, unpaid_order, signature):
        order_id, reference, _ = unpaid_order
        response = _webhook(app.test_client(), {"event": "charge.success", "data": {"reference": reference}},
                            signature=signature)
        assert response.status_code == 401
        assert _order(app, order_id).payment_status == "awaiting_payment"

    def test_webhook_is_reverified_with_paystack(self, client, app, unpaid_order):
        # Even a correctly signed "charge.success" isn't taken at its word:
        # if Paystack's API says the charge failed, the order stays unpaid.
        order_id, reference, _ = unpaid_order
        app.extensions["payment_gateway"].outcomes[reference] = {"status": "failed"}
        _webhook(app.test_client(), {"event": "charge.success", "data": {"reference": reference}})
        assert _order(app, order_id).payment_status == "awaiting_payment"

    def test_unknown_reference_and_other_events_are_acknowledged(self, client, app):
        anonymous = app.test_client()
        assert _webhook(anonymous, {"event": "charge.success", "data": {"reference": "nope"}}).status_code == 200
        assert _webhook(anonymous, {"event": "transfer.success", "data": {}}).status_code == 200


class TestStockHold:
    def test_unpaid_order_expires_and_releases_stock(self, client, app, unpaid_order):
        order_id, _, item_id = unpaid_order
        _expire(app, order_id)
        client.get("/api/items")   # any catalog view runs the release

        order = _order(app, order_id)
        assert order.payment_status == "expired"
        assert _stock(app, item_id) == 10   # both units back on sale
        with app.app_context():
            assert {p.status for p in Purchase.query.filter_by(order_id=order_id)} == {"cancelled"}
        assert client.post(f"/api/payments/orders/{order_id}/pay").status_code == 409

    def test_expiry_cli_command(self, client, app, unpaid_order):
        order_id, _, _ = unpaid_order
        _expire(app, order_id)
        result = app.test_cli_runner().invoke(args=["expire-orders"])
        assert "Released 1" in result.output
        assert _order(app, order_id).payment_status == "expired"

    def test_late_payment_with_stock_available_goes_through(self, client, app, unpaid_order):
        order_id, reference, item_id = unpaid_order
        _expire(app, order_id)
        client.get("/api/items")                      # expired: stock back to 10
        _verify(client, reference)                # ...but the payment did happen
        assert _order(app, order_id).payment_status == "paid"
        assert _stock(app, item_id) == 8          # re-reserved
        with app.app_context():
            assert {p.status for p in Purchase.query.filter_by(order_id=order_id)} == {"pending"}

    def test_late_payment_after_sell_out_is_flagged_for_refund(self, client, app, unpaid_order):
        order_id, reference, item_id = unpaid_order
        _expire(app, order_id)
        client.get("/api/items")
        with app.app_context():   # someone else bought everything in the meantime
            _db.session.get(Item, item_id).stock = 0
            _db.session.commit()
        _verify(client, reference)
        order = _order(app, order_id)
        assert order.payment_status == "refund_due"
        assert _stock(app, item_id) == 0          # never goes negative
        # ...and the money goes straight back, without waiting for an admin.
        assert order.refund_status == "pending"
        assert app.extensions["payment_gateway"].refunds[0]["amount"] == 2_500_000


class TestOnlyPaidOrdersCount:
    def test_unpaid_order_cannot_be_fulfilled(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        admin = admin_client(app)
        response = admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "fulfilled"})
        assert response.status_code == 409
        _verify(client, reference)
        assert admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "fulfilled"}).status_code == 200

    def test_revenue_counts_only_paid_orders(self, client, app, unpaid_order):
        admin = admin_client(app)
        assert admin.get("/api/admin/stats").json["total_revenue"] == 0      # unpaid: not revenue
        _verify(client, unpaid_order[1])
        assert admin.get("/api/admin/stats").json["total_revenue"] == 25000

    def test_unpaid_order_does_not_unlock_reviews(self, client, app, unpaid_order):
        _, reference, item_id = unpaid_order
        review = {"rating": 5, "comment": "Great"}
        assert client.post(f"/api/items/{item_id}/reviews", json=review).status_code == 403
        _verify(client, reference)
        assert client.post(f"/api/items/{item_id}/reviews", json=review).status_code == 201

    def test_history_and_admin_show_payment_status(self, client, app, unpaid_order):
        order_id, _, _ = unpaid_order
        assert client.get("/api/purchases/history").json[0]["payment_status"] == "awaiting_payment"
        orders = admin_client(app).get("/api/admin/orders").json["orders"]
        assert next(o for o in orders if o["order_id"] == order_id)["payment_status"] == "awaiting_payment"


class TestAdminPaymentFilter:
    def test_filter_by_payment_status(self, client, app, unpaid_order):
        unpaid_id = unpaid_order[0]
        client.post("/api/cart/add", json={"item_id": unpaid_order[2], "quantity": 1})
        paid_id = checkout(client).json["order_id"]          # pays by default
        admin = admin_client(app)

        ids = lambda qs: [o["order_id"] for o in admin.get(f"/api/admin/orders?{qs}").json["orders"]]
        assert ids("payment=awaiting_payment") == [unpaid_id]
        assert ids("payment=paid") == [paid_id]
        # "Paid, to fulfil": pending AND paid; the unpaid order is pending too but excluded.
        assert ids("status=pending&payment=paid") == [paid_id]
        assert admin.get("/api/admin/orders?payment=bogus").status_code == 400


def _outbox(app):
    return app.extensions.get("email_outbox", [])


def _cancel(admin, order_id):
    return admin.patch(f"/api/admin/orders/{order_id}/status", json={"status": "cancelled"})


class TestPaymentEmails:
    def test_payment_received_email_sent_once(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        _verify(client, reference)                                    # browser return, twice
        _webhook(client, {"event": "charge.success", "data": {"reference": reference}})   # + webhook
        mails = [m for m in _outbox(app) if m["subject"].startswith("Payment received")]
        assert len(mails) == 1                                        # exactly once
        assert mails[0]["to"] == "customer@example.com"
        assert "NGN 25,000" in mails[0]["body"] and order_id in mails[0]["body"]

    def test_no_email_for_unpaid_order(self, client, app, unpaid_order):
        app.extensions["payment_gateway"].outcomes[unpaid_order[1]] = {"status": "failed"}
        _verify(client, unpaid_order[1])
        assert not any(m["subject"].startswith("Payment received") for m in _outbox(app))


class TestAutomaticRefunds:
    def test_cancelling_paid_order_refunds_full_amount(self, client, app, unpaid_order):
        order_id, reference, item_id = unpaid_order
        _verify(client, reference)
        response = _cancel(admin_client(app), order_id)
        assert response.status_code == 200
        assert response.json["refund_status"] == "pending"
        assert "Refund of" in response.json["message"]
        refunds = app.extensions["payment_gateway"].refunds
        assert len(refunds) == 1
        assert refunds[0]["reference"] == reference and refunds[0]["amount"] == 2_500_000
        assert _stock(app, item_id) == 10                             # restocked too
        order = _order(app, order_id)
        assert order.refund_status == "pending" and order.refund_amount_kobo == 2_500_000
        assert any(m["subject"].startswith("Refund on its way") for m in _outbox(app))

    def test_cancelling_unpaid_order_refunds_nothing(self, client, app, unpaid_order):
        _cancel(admin_client(app), unpaid_order[0])
        assert app.extensions["payment_gateway"].refunds == []
        assert _order(app, unpaid_order[0]).refund_status is None

    def test_failed_refund_is_recorded_and_can_be_retried(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        fake = app.extensions["payment_gateway"]
        fake.refund_error = PaymentError("Paystack is down.", 502)
        admin = admin_client(app)
        response = _cancel(admin, order_id)
        assert response.status_code == 200                           # the cancellation stands
        assert response.json["refund_status"] == "failed" and "Retry refund" in response.json["message"]
        assert _order(app, order_id).refund_status == "failed"
        assert not any(m["subject"].startswith("Refund") for m in _outbox(app))   # nothing promised

        assert admin.post(f"/api/admin/orders/{order_id}/refund").status_code == 502  # still down
        fake.refund_error = None
        response = admin.post(f"/api/admin/orders/{order_id}/refund")
        assert response.status_code == 200 and response.json["refund_status"] == "pending"
        assert len(fake.refunds) == 3

    def test_no_double_refund(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        admin = admin_client(app)
        _cancel(admin, order_id)
        assert admin.post(f"/api/admin/orders/{order_id}/refund").status_code == 409  # nothing failed
        assert len(app.extensions["payment_gateway"].refunds) == 1

    def test_retry_requires_admin(self, client, app, unpaid_order):
        assert client.post(f"/api/admin/orders/{unpaid_order[0]}/refund").status_code == 403


class TestRefundWebhooks:
    @pytest.fixture
    def refunding(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        _cancel(admin_client(app), order_id)
        return order_id, reference

    def test_processed_event_completes_refund(self, client, app, refunding):
        order_id, reference = refunding
        assert _webhook(client, {"event": "refund.processed",
                                 "data": {"transaction_reference": reference}}).status_code == 200
        order = _order(app, order_id)
        assert order.refund_status == "processed" and order.refunded_at is not None

    def test_failed_event_marks_failed(self, client, app, refunding):
        order_id, reference = refunding
        _webhook(client, {"event": "refund.failed", "data": {"transaction": {"reference": reference}}})
        assert _order(app, order_id).refund_status == "failed"

    def test_processed_never_moves_backwards(self, client, app, refunding):
        order_id, reference = refunding
        _webhook(client, {"event": "refund.processed", "data": {"transaction_reference": reference}})
        _webhook(client, {"event": "refund.pending", "data": {"transaction_reference": reference}})
        _webhook(client, {"event": "refund.failed", "data": {"transaction_reference": reference}})
        assert _order(app, order_id).refund_status == "processed"

    def test_refund_event_for_order_we_never_refunded_is_ignored(self, client, app, unpaid_order):
        order_id, reference, _ = unpaid_order
        _verify(client, reference)
        _webhook(client, {"event": "refund.processed", "data": {"transaction_reference": reference}})
        assert _order(app, order_id).refund_status is None

    def test_forged_refund_webhook_rejected(self, client, app, refunding):
        order_id, reference = refunding
        response = _webhook(client, {"event": "refund.processed", "data": {"transaction_reference": reference}},
                            signature="0" * 128)
        assert response.status_code == 401
        assert _order(app, order_id).refund_status == "pending"


class TestBackgroundExpiry:
    def test_one_pass_releases_expired_order(self, client, app, unpaid_order):
        from app.services.background import run_expiry_once
        order_id, _, item_id = unpaid_order
        _expire(app, order_id)
        assert run_expiry_once(app) == 1          # no request needed
        assert _order(app, order_id).payment_status == "expired"
        assert _stock(app, item_id) == 10
        assert run_expiry_once(app) == 0          # nothing left to do

    @pytest.mark.app_config(ORDER_EXPIRY_INTERVAL_SECONDS=0.05)
    def test_timer_thread_runs_and_stops(self, client, app, unpaid_order):
        import time
        from app.services.background import start_background_jobs
        order_id, _, item_id = unpaid_order
        _expire(app, order_id)
        thread, stop = start_background_jobs(app)
        try:
            deadline = time.monotonic() + 5
            while _order(app, order_id).payment_status != "expired" and time.monotonic() < deadline:
                time.sleep(0.05)
        finally:
            stop.set()
            thread.join(timeout=5)
        assert not thread.is_alive()
        assert _order(app, order_id).payment_status == "expired"
        assert _stock(app, item_id) == 10

    @pytest.mark.app_config(ORDER_EXPIRY_INTERVAL_SECONDS=0)
    def test_timer_can_be_turned_off(self, app):
        from app.services.background import start_background_jobs
        assert start_background_jobs(app) is None


def test_history_shows_refund_status(client, app, unpaid_order):
    order_id, reference, _ = unpaid_order
    _verify(client, reference)
    _cancel(admin_client(app), order_id)
    assert client.get("/api/purchases/history").json[0]["refund_status"] == "pending"
    assert client.get(f"/api/purchases/order/{order_id}").json["refund_status"] == "pending"
