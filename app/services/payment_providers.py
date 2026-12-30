"""Payment gateways.

A gateway is anything with these three methods:

    initialize(email, amount_kobo, reference, callback_url, metadata) -> checkout URL
    verify(reference)  -> {"status", "amount", "currency", "reference", "id", "channel"}
    refund(reference, amount_kobo, note) -> {"id", "status"}

services/payments.py holds all the business rules (when an order counts
as paid, stock holds, refunds) and only talks to a gateway through that
interface, so adding a provider means adding a class here and nothing
else.

Two gateways exist:
  PaystackGateway  real payments through Paystack's API.
  DemoGateway      a SIMULATED gateway for demonstrations. No money
                   moves. The visitor picks the outcome on a clearly
                   labelled page, and orders paid this way are marked
                   as demo payments everywhere they appear.
"""
import requests
from flask import current_app

from app.extensions import db
from app.models.demo_payment import DemoPayment


class PaymentError(Exception):
    """A payment couldn't be started or checked. Carries the HTTP status
    the route should return (same pattern as PurchaseError/OrderError)."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class PaystackGateway:
    name = "paystack"

    def __init__(self, secret_key, base_url):
        self.secret_key = secret_key
        self.base_url = base_url.rstrip("/")

    def _request(self, method, path, **kwargs):
        if not self.secret_key:
            raise PaymentError("Payments aren't configured on this server yet.", 503)
        try:
            response = requests.request(
                method, f"{self.base_url}{path}",
                headers={"Authorization": f"Bearer {self.secret_key}"},
                timeout=15,   # never hang a customer's request on a slow network
                **kwargs,
            )
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            current_app.logger.error("paystack_unreachable", extra={"path": path, "error": str(exc)})
            raise PaymentError("Couldn't reach the payment provider. Please try again in a moment.", 502)
        if response.status_code >= 400 or not body.get("status"):
            current_app.logger.error("paystack_error", extra={"path": path, "status": response.status_code,
                                                              "paystack_message": body.get("message")})
            raise PaymentError("The payment provider couldn't process this request. Please try again.", 502)
        return body["data"]

    def initialize(self, *, email, amount_kobo, reference, callback_url, metadata):
        """Starts a transaction; returns Paystack's hosted checkout URL."""
        data = self._request("POST", "/transaction/initialize", json={
            "email": email,
            "amount": amount_kobo,     # Paystack amounts are in kobo
            "currency": "NGN",
            "reference": reference,
            "callback_url": callback_url,
            "metadata": metadata,
        })
        return data["authorization_url"]

    def verify(self, reference):
        """Paystack's own record of the transaction: status, amount, currency..."""
        return self._request("GET", f"/transaction/verify/{reference}")

    def refund(self, *, reference, amount_kobo, note):
        """Asks Paystack to refund a successful transaction. The refund
        starts as pending; Paystack later sends refund.processed /
        refund.failed webhooks."""
        return self._request("POST", "/refund", json={
            "transaction": reference,
            "amount": amount_kobo,
            "merchant_note": note,
        })


class DemoGateway:
    """Simulated payments. See the module docstring."""
    name = "demo"

    def initialize(self, *, email, amount_kobo, reference, callback_url, metadata):
        db.session.add(DemoPayment(reference=reference, amount_kobo=amount_kobo, status="pending"))
        db.session.commit()
        # Our own page plays the part of the gateway's hosted checkout.
        return f"{current_app.config['SITE_URL']}/checkout/demo-payment?reference={reference}"

    def verify(self, reference):
        payment = db.session.get(DemoPayment, reference)
        if payment is None:
            return {"status": "abandoned", "reference": reference}
        return {
            "id": f"demo-{reference[-10:]}",
            "status": {"success": "success", "failed": "failed"}.get(payment.status, "abandoned"),
            "reference": reference,
            "amount": payment.amount_kobo,
            "currency": "NGN",
            "channel": "demo",
        }

    def refund(self, *, reference, amount_kobo, note):
        # Nothing was charged, so there is nothing to send back: the
        # "refund" completes immediately.
        return {"id": f"demo-refund-{reference[-10:]}", "status": "processed"}

    @staticmethod
    def set_outcome(reference, outcome):
        """Records the visitor's choice on the demo payment page."""
        payment = db.session.get(DemoPayment, reference)
        if payment is None or payment.status != "pending":
            return False
        payment.status = outcome
        db.session.commit()
        return True


def gateway():
    """The gateway to use: a test fake if one is installed, else whatever
    PAYMENT_PROVIDER names."""
    fake = current_app.extensions.get("payment_gateway")
    if fake is not None:
        return fake
    if current_app.config["PAYMENT_PROVIDER"] == "demo":
        return DemoGateway()
    return PaystackGateway(current_app.config["PAYSTACK_SECRET_KEY"], current_app.config["PAYSTACK_API_BASE"])


def provider_name():
    return getattr(gateway(), "name", current_app.config["PAYMENT_PROVIDER"])
