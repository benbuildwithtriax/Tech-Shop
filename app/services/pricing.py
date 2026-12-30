"""What an order costs: subtotal, promo-code discount, delivery fee, total.

One function (price_lines) is used for the cart page's estimate AND for
checkout, so the amount a customer is shown is computed by exactly the
code that later charges it. All money here is whole naira.
"""
from app.extensions import db
from app.models.coupon import Coupon
from app.models.item import Item
from app.models.item_variant import ItemVariant
from app.services.settings import get_settings

SHIPPING_METHODS = ("standard", "express")

# Business days from dispatch, (min, max). Lagos orders leave from the
# same city as the warehouse, so they arrive sooner.
_DELIVERY_DAYS = {
    "standard": {"Lagos": (1, 2), "default": (3, 5)},
    "express": {"Lagos": (1, 1), "default": (1, 2)},
}


class PricingError(Exception):
    def __init__(self, message, status_code=400, code=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def delivery_estimate(method, state=None):
    low, high = _DELIVERY_DAYS[method].get(state or "", _DELIVERY_DAYS[method]["default"])
    if low == high:
        return "Next business day" if low == 1 else f"{low} business days"
    return f"{low}-{high} business days"


def shipping_options(subtotal, state=None):
    """Both delivery methods with their fee for this subtotal."""
    s = get_settings()
    free = s["free_shipping_threshold"] > 0 and subtotal >= s["free_shipping_threshold"]
    return [
        {"id": "standard", "name": "Standard delivery",
         "fee": 0 if free else s["shipping_standard_fee"],
         "estimate": delivery_estimate("standard", state)},
        {"id": "express", "name": "Express delivery",
         "fee": s["shipping_express_fee"],
         "estimate": delivery_estimate("express", state)},
    ]


def find_coupon(code):
    code = (code or "").strip().upper()
    return Coupon.query.filter_by(code=code).first() if code else None


def coupon_discount(coupon, subtotal):
    """Naira off for this subtotal, or raises PricingError saying why the
    code can't be used."""
    if coupon is None or not coupon.is_active:
        raise PricingError("That promo code isn't valid.", code="coupon_invalid")
    if coupon.is_expired():
        raise PricingError("That promo code has expired.", code="coupon_invalid")
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        raise PricingError("That promo code has been fully used.", code="coupon_invalid")
    if subtotal < coupon.min_subtotal:
        raise PricingError(f"That promo code needs a subtotal of at least ₦{coupon.min_subtotal:,}.",
                           code="coupon_invalid")
    amount = subtotal * coupon.value // 100 if coupon.kind == "percent" else coupon.value
    return min(amount, subtotal)


def resolve_line(item_id, variant_id):
    """(item, variant) for a cart line, or raises if it can't be bought."""
    item = Item.get_active(item_id)
    if item is None:
        raise PricingError("That product is no longer available.", 404)
    options = item.active_variants
    variant = None
    if variant_id is not None:
        variant = db.session.get(ItemVariant, variant_id)
        if variant is None or variant.item_id != item.id or not variant.is_active:
            raise PricingError(f"That option of {item.name} is no longer available.", 404)
    elif options:
        raise PricingError(f"Choose an option for {item.name}.", 400, code="variant_required")
    return item, variant


def describe_line(item, variant, quantity):
    unit = variant.effective_price() if variant else item.price
    stock = variant.stock if variant else item.stock
    return {
        "item_id": item.id,
        "variant_id": variant.id if variant else None,
        "variant_name": variant.name if variant else None,
        "item_name": item.name,
        "item_url": item.url,
        "image_url": item.get_image_url(),
        "unit_price": unit,
        "compare_at_price": item.compare_at_price if item.on_sale and not variant else None,
        "quantity": quantity,
        "line_total": unit * quantity,
        "available_stock": stock,
    }


def price_lines(lines, shipping_method="standard", coupon_code=None, state=None):
    """Totals for already-described lines (see describe_line).

    A bad promo code doesn't fail the quote: the totals come back without
    it and `coupon.error` says why, so the cart can keep showing prices.
    Checkout, which must not silently drop a discount the customer
    expects, checks `coupon.error` itself.
    """
    if shipping_method not in SHIPPING_METHODS:
        raise PricingError("Choose standard or express delivery.")
    subtotal = sum(line["line_total"] for line in lines)

    discount, coupon_info = 0, None
    if coupon_code and coupon_code.strip():
        coupon = find_coupon(coupon_code)
        try:
            discount = coupon_discount(coupon, subtotal)
            coupon_info = {"code": coupon.code, "description": coupon.description, "error": None}
        except PricingError as err:
            coupon_info = {"code": coupon_code.strip().upper(), "description": None, "error": err.message}

    options = shipping_options(subtotal, state)
    shipping = next(o for o in options if o["id"] == shipping_method)["fee"] if lines else 0
    settings = get_settings()
    return {
        "lines": lines,
        "item_count": sum(line["quantity"] for line in lines),
        "subtotal": subtotal,
        "discount": discount,
        "shipping": shipping,
        "total": subtotal - discount + shipping,
        "coupon": coupon_info,
        "shipping_method": shipping_method,
        "shipping_options": options,
        "free_shipping_threshold": settings["free_shipping_threshold"],
    }
