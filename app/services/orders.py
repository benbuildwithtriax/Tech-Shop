from app.extensions import db
from app.models.order import Order
from app.models.purchase import Purchase
from app.services import inventory
from app.utils.time import utcnow


# ------------------------------------------------------------
# ORDER STATUS LIFECYCLE: the single source of truth.
#
#     pending ──► shipped ──► fulfilled   (delivered; final)
#        │ └──────────────────────▲       (collected / handed over directly)
#        └────► cancelled                 (final; stock restored exactly once)
#
# Both end states are final on purpose:
# - cancelled → anything: cancelling put the stock back, so reopening
#   would have to take it out again, and that stock may already have
#   been sold to someone else. Customers re-order instead.
# - shipped/fulfilled → cancelled: the goods have left the building, so
#   "restocking" them would add stock that doesn't physically exist.
#   Returns need their own flow, not a status flip.
# ------------------------------------------------------------
ORDER_STATUSES = ("pending", "shipped", "fulfilled", "cancelled")

ALLOWED_TRANSITIONS = {
    "pending": {"shipped", "fulfilled", "cancelled"},
    "shipped": {"fulfilled"},
    "fulfilled": set(),
    "cancelled": set(),
}

# What customers and admins read. The stored values stay stable.
STATUS_LABELS = {"pending": "Processing", "shipped": "Shipped", "fulfilled": "Delivered", "cancelled": "Cancelled"}


class OrderError(Exception):
    """Raised when a status change isn't allowed. Carries the HTTP status
    code the route should return, same pattern as PurchaseError in
    services/purchases.py."""

    def __init__(self, message, status_code):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def change_order_status(order_id, new_status, *, carrier=None, tracking_number=None):
    """Moves every line of an order to new_status, restocking on cancel.

    Does NOT commit. The caller commits once, so the status change and
    the restock land together or not at all, same contract as
    fulfill_purchase(). On OrderError the caller should roll back.
    """
    purchases = Purchase.query.filter_by(order_id=order_id).all()
    if not purchases:
        raise OrderError("Order not found.", 404)

    # Every line of an order always shares one status, because this
    # function is the only thing that changes it and it updates every
    # line together. So the first line speaks for the whole order.
    current_status = purchases[0].status

    if new_status == current_status:
        raise OrderError(f"Order is already {current_status}.", 400)

    order = Order.query.filter_by(order_id=order_id).first()

    # Nothing ships until it's paid. Checked here, the one place every
    # status change goes through, so no route or script can skip it.
    if new_status in ("shipped", "fulfilled"):
        if order is not None and order.payment_status != "paid":
            raise OrderError("This order hasn't been paid yet, so it can't be fulfilled.", 409)

    if new_status not in ALLOWED_TRANSITIONS.get(current_status, set()):
        raise OrderError(f"A {current_status} order can't be changed to {new_status}.", 400)

    # Compare-and-set: the UPDATE only matches rows still in the status
    # we read above. If another request (say, a second admin clicking
    # "cancel" at the same moment) changed the order in between, the row
    # count comes back short and we stop here. Without this, two
    # simultaneous cancels would both pass the checks and restock twice.
    updated = (
        Purchase.query
        .filter(Purchase.order_id == order_id, Purchase.status == current_status)
        .update({Purchase.status: new_status}, synchronize_session=False)
    )
    if updated != len(purchases):
        raise OrderError("This order was just changed by someone else. Refresh and try again.", 409)

    # Restock runs only after winning the compare-and-set, so it can
    # happen at most once per order.
    if new_status == "cancelled":
        for p in purchases:
            if p.item_id is not None:
                inventory.return_stock(p.item_id, p.variant_id, p.quantity, order_id=order_id)

    # Keep the order-level copy in step (see models/order.py).
    if order is not None:
        order.status = new_status
        now = utcnow()
        if new_status == "shipped":
            order.shipped_at = now
            order.carrier = (carrier or "").strip() or order.carrier
            order.tracking_number = (tracking_number or "").strip() or order.tracking_number
        elif new_status == "fulfilled":
            order.delivered_at = now
            order.shipped_at = order.shipped_at or now

    return new_status
