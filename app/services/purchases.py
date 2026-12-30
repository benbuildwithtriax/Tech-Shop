import uuid

from sqlalchemy import update

from app.extensions import db
from app.models.coupon import Coupon
from app.models.order import Order
from app.models.purchase import Purchase
from app.services import inventory
from app.services.pricing import PricingError, describe_line, price_lines, resolve_line


class PurchaseError(Exception):
    """Raised when a purchase can't be fulfilled (bad item, insufficient
    stock, unusable promo code).

    Carries the HTTP status code the calling route should return, so
    every route translates it into a JSON response the same way.
    """

    def __init__(self, message, status_code, code=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def fulfill_purchase(user_id, line_items, delivery, shipping_method="standard", coupon_code=None):
    """Creates the Order (delivery details and money), reserves stock, and
    creates one Purchase row per line item.

    line_items: list of (item_id, quantity) or (item_id, quantity, variant_id).
    delivery:   dict already validated and normalised by DeliverySchema.

    Does NOT call db.session.commit(): the caller commits once, after
    staging any other changes (like emptying the cart) in the same
    transaction, so the order, its lines, the stock changes and the
    emptied cart land together or not at all. On PurchaseError, the
    caller is responsible for calling db.session.rollback().
    """
    order_id = str(uuid.uuid4())

    # Resolve and price every line from the database first. Prices never
    # come from the client.
    resolved = []
    for entry in line_items:
        item_id, quantity = entry[0], entry[1]
        variant_id = entry[2] if len(entry) > 2 else None
        try:
            item, variant = resolve_line(item_id, variant_id)
        except PricingError as err:
            raise PurchaseError(err.message if err.status_code != 404 or variant_id else "Item not found.",
                                err.status_code, err.code)
        resolved.append((item, variant, quantity))

    try:
        quote = price_lines(
            [describe_line(item, variant, quantity) for item, variant, quantity in resolved],
            shipping_method=shipping_method, coupon_code=coupon_code, state=delivery.get("state"),
        )
    except PricingError as err:
        raise PurchaseError(err.message, err.status_code, err.code)
    if quote["coupon"] and quote["coupon"]["error"]:
        # Never drop a discount silently: the customer saw a lower total.
        raise PurchaseError(quote["coupon"]["error"], 400, "coupon_invalid")

    applied_code = quote["coupon"]["code"] if quote["coupon"] else None
    if applied_code:
        # Claim one use, atomically: with max_uses=1, two simultaneous
        # checkouts can't both take it.
        claimed = db.session.execute(
            update(Coupon)
            .where(Coupon.code == applied_code,
                   (Coupon.max_uses.is_(None)) | (Coupon.used_count < Coupon.max_uses))
            .values(used_count=Coupon.used_count + 1)
        ).rowcount
        if claimed != 1:
            raise PurchaseError("That promo code has been fully used.", 400, "coupon_invalid")

    db.session.add(Order(
        order_id=order_id,
        user_id=user_id,
        recipient_name=delivery["recipient_name"],
        phone=delivery["phone"],
        address_line1=delivery["address_line1"],
        address_line2=delivery.get("address_line2"),
        city=delivery["city"],
        state=delivery["state"],
        delivery_notes=delivery.get("notes"),
        status="pending",
        shipping_method=shipping_method,
        subtotal_kobo=quote["subtotal"] * 100,
        discount_kobo=quote["discount"] * 100,
        shipping_kobo=quote["shipping"] * 100,
        coupon_code=applied_code,
    ))
    # The order row must exist before the stock ledger and the lines
    # reference its id.
    db.session.flush()

    purchases = []
    for item, variant, quantity in resolved:
        if not inventory.take_stock(item.id, variant.id if variant else None, quantity, order_id=order_id):
            raise PurchaseError(f"Not enough stock for {item.name}.", 400)

        purchase = Purchase(
            user_id=user_id,
            item_id=item.id,
            item_name=item.name,
            variant_id=variant.id if variant else None,
            variant_name=variant.name if variant else None,
            order_id=order_id,
            quantity=quantity,
            price_at_purchase=variant.effective_price() if variant else item.price,
        )
        db.session.add(purchase)
        purchases.append(purchase)

    return order_id, purchases
