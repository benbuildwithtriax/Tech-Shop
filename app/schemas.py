import re

from datetime import timezone

from marshmallow import Schema, ValidationError, fields, validate, pre_load, validates_schema

from app.services.orders import ORDER_STATUSES


def normalize_email(value):
    """The ONE definition of "the same email": surrounding spaces
    trimmed, all lowercase. Used by NormalizedEmail below and by
    scripts outside the request cycle (promote_admin.py), so every way
    an email enters the system agrees on what it is."""
    return value.strip().lower()


class NormalizedEmail(fields.Email):
    """An Email field that normalizes BEFORE validating.

    Without this, "Alice@Example.com" and "alice@example.com" were two
    different accounts, and typing your email with different
    capitalization at login said "Invalid email or password." Domains
    are case-insensitive by standard. The local part (before the @)
    technically may not be, but no real mail provider treats it that
    way, so one lowercase form per address is the practical rule.

    Normalizing in _deserialize means the Email format validator (and
    every query the route runs after it) sees the cleaned value, so
    what's validated is exactly what's stored and looked up.
    """

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, str):
            value = normalize_email(value)
        return super()._deserialize(value, attr, data, **kwargs)


class RegisterSchema(Schema):
    """Validates POST /register bodies.

    fields.Email checks basic email format (has @, a domain, etc.) —
    it does not verify the mailbox actually exists.
    """
    email = NormalizedEmail(
        required=True,
        error_messages={
            "required": "Email is required.",
            "invalid": "Enter a valid email address.",
        },
    )
    password = fields.String(
        required=True,
        validate=validate.Length(min=8, error="Password must be at least 8 characters long."),
        error_messages={"required": "Password is required."},
    )


class ItemSchema(Schema):
    """Validates admin item create/update bodies.

    Used with default settings for POST /items (all required fields
    must be present), and with partial=True for PUT /items/<id>
    (only the fields the client sends are validated).
    """
    name = fields.String(
        required=True,
        validate=validate.Length(min=1, error="Name is required."),
    )
    description = fields.String(load_default="")
    details = fields.String(load_default="")
    # Prices are WHOLE NAIRA, stored in an Integer column (items.price,
    # purchases.price_at_purchase). Integer, not Float, because floats
    # can't represent money exactly (0.1 + 0.2 != 0.3), and the old
    # Float field let "19.99" into an Integer column: SQLite quietly kept
    # the decimal, while PostgreSQL would round it.
    # strict=True rejects 19.99, 12500.0 and "12500" alike: the client
    # must send a real JSON integer, so nothing is guessed or truncated.
    # If kobo are ever needed, store an integer number of kobo, never a
    # float.
    price = fields.Integer(
        required=True,
        strict=True,
        validate=validate.Range(min=1, error="Price must be at least ₦1."),
        error_messages={"invalid": "Price must be a whole number of naira (no kobo)."},
    )
    stock = fields.Integer(
        load_default=0,
        strict=True,
        validate=validate.Range(min=0, error="Stock cannot be negative."),
        error_messages={"invalid": "Stock must be a whole number."},
    )
    category_id = fields.Integer(load_default=None, allow_none=True)
    brand_id = fields.Integer(load_default=None, allow_none=True)
    sku = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=60))
    # The "was" price for a sale. null clears it.
    compare_at_price = fields.Integer(
        load_default=None, allow_none=True, strict=True,
        validate=validate.Range(min=1, error="The original price must be at least ₦1."),
        error_messages={"invalid": "The original price must be a whole number of naira."},
    )
    is_featured = fields.Boolean(load_default=False, truthy={True}, falsy={False})
    specs = fields.List(fields.Nested(lambda: SpecRowSchema()), load_default=list,
                        validate=validate.Length(max=40, error="A product can have at most 40 specification rows."))

    @validates_schema
    def _sale_price_is_higher(self, data, **kwargs):
        compare, price = data.get("compare_at_price"), data.get("price")
        if compare is not None and price is not None and compare <= price:
            raise ValidationError("The original price must be higher than the selling price.", "compare_at_price")


class SpecRowSchema(Schema):
    label = fields.String(required=True, validate=validate.Length(min=1, max=60))
    value = fields.String(required=True, validate=validate.Length(min=1, max=200))


class VariantSchema(Schema):
    """One row of PUT /admin/items/<id>/variants."""
    id = fields.Integer(load_default=None, allow_none=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=80, error="Option name is required."))
    sku = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=60))
    price = fields.Integer(load_default=None, allow_none=True, strict=True,
                           validate=validate.Range(min=1, error="Price must be at least ₦1."))
    stock = fields.Integer(load_default=0, strict=True,
                           validate=validate.Range(min=0, error="Stock cannot be negative."))


class CategorySchema(Schema):
    name = fields.String(
        required=True,
        validate=validate.Length(min=1, max=50, error="Category name must be between 1 and 50 characters."),
    )
    description = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=300))


class BrandSchema(Schema):
    name = fields.String(
        required=True,
        validate=validate.Length(min=1, max=50, error="Brand name must be between 1 and 50 characters."),
    )
    description = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=300))


class CouponSchema(Schema):
    code = fields.String(required=True, validate=validate.Regexp(
        r"^[A-Za-z0-9_-]{3,40}$", error="Use 3-40 letters, numbers, dashes or underscores."))
    description = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=200))
    kind = fields.String(required=True, validate=validate.OneOf(("percent", "fixed"), error="Choose percent or fixed."))
    value = fields.Integer(required=True, strict=True, validate=validate.Range(min=1, error="Value must be at least 1."))
    min_subtotal = fields.Integer(load_default=0, strict=True, validate=validate.Range(min=0))
    max_uses = fields.Integer(load_default=None, allow_none=True, strict=True, validate=validate.Range(min=1))
    expires_at = fields.AwareDateTime(load_default=None, allow_none=True, default_timezone=timezone.utc)
    is_active = fields.Boolean(load_default=True, truthy={True}, falsy={False})

    @validates_schema
    def _percent_in_range(self, data, **kwargs):
        if data.get("kind") == "percent" and data.get("value", 0) > 100:
            raise ValidationError("A percentage can't be more than 100.", "value")


class AdjustStockSchema(Schema):
    item_id = fields.Integer(required=True, strict=True)
    variant_id = fields.Integer(load_default=None, allow_none=True, strict=True)
    delta = fields.Integer(required=True, strict=True,
                           validate=validate.Range(min=-100000, max=100000),
                           error_messages={"invalid": "Enter a whole number, e.g. 12 or -3."})
    reason = fields.String(required=True, validate=validate.OneOf(
        ("restock", "adjustment", "correction", "damaged"), error="Choose a reason."))
    note = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=200))


class NewsletterSchema(Schema):
    email = NormalizedEmail(required=True, error_messages={
        "required": "Email is required.", "invalid": "Enter a valid email address."})

class LoginSchema(Schema):
    """Validates POST /auth/login bodies. Deliberately no length/format
    rules on password beyond "present" — that's a registration-time
    concern, not a login-time one."""
    email = NormalizedEmail(
        required=True,
        error_messages={
            "required": "Email is required.",
            "invalid": "Enter a valid email address.",
        },
    )
    password = fields.String(
        required=True,
        error_messages={"required": "Password is required."},
    )


class ForgotPasswordSchema(Schema):
    email = NormalizedEmail(
        required=True,
        error_messages={
            "required": "Email is required.",
            "invalid": "Enter a valid email address.",
        },
    )


class ResetPasswordSchema(Schema):
    token = fields.String(
        required=True,
        validate=validate.Length(min=1, error="Reset token is required."),
    )
    new_password = fields.String(
        required=True,
        validate=validate.Length(min=8, error="Password must be at least 8 characters long."),
    )


class AddToCartSchema(Schema):
    item_id = fields.Integer(required=True, strict=True)
    variant_id = fields.Integer(load_default=None, allow_none=True, strict=True)
    quantity = fields.Integer(
        load_default=1,
        strict=True,
        validate=validate.Range(min=1, error="Quantity must be a positive whole number."),
    )


class UpdateCartItemSchema(Schema):
    quantity = fields.Integer(
        required=True,
        strict=True,
        validate=validate.Range(min=1, error="Quantity must be at least 1."),
    )

class OrderStatusSchema(Schema):
    carrier = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=60))
    tracking_number = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=80))

    # Validates only that the value is a real status. Whether the order
    # may move to it from where it is now is a business rule, checked
    # in services/orders.py (ALLOWED_TRANSITIONS).
    status = fields.String(
        required=True,
        validate=validate.OneOf(
            ORDER_STATUSES,
            error=f"Status must be one of: {', '.join(ORDER_STATUSES)}.",
        ),
    )

class ReviewSchema(Schema):
    rating = fields.Integer(
        required=True,
        strict=True,
        validate=validate.Range(min=1, max=5, error="Rating must be between 1 and 5."),
    )
    comment = fields.String(
        load_default="",
        validate=validate.Length(max=1000, error="Comment must be 1000 characters or fewer."),
    )


# ------------------------------------------------------------
# PROFILE
# ------------------------------------------------------------

class UpdateDisplayNameSchema(Schema):
    display_name = fields.String(
        required=True,
        validate=validate.Length(min=1, max=50, error="Display name must be between 1 and 50 characters."),
    )

    @pre_load
    def strip_whitespace(self, data, **kwargs):
        # Runs BEFORE validate.Length, which matters: without this, a
        # display_name of "   " has length 3 and sails past min=1 as
        # "non-empty," only to get silently emptied out by the route's
        # own .strip() afterward. Stripping here means the length check
        # actually validates what's about to get stored.
        if isinstance(data, dict) and isinstance(data.get("display_name"), str):
            data = {**data, "display_name": data["display_name"].strip()}
        return data


class ChangeEmailSchema(Schema):
    new_email = NormalizedEmail(
        required=True,
        error_messages={
            "required": "New email is required.",
            "invalid": "Enter a valid email address.",
        },
    )
    current_password = fields.String(
        required=True,
        error_messages={"required": "Enter your current password to confirm this change."},
    )


class ChangePasswordSchema(Schema):
    current_password = fields.String(
        required=True,
        error_messages={"required": "Current password is required."},
    )
    new_password = fields.String(
        required=True,
        validate=validate.Length(min=8, error="New password must be at least 8 characters long."),
    )
    confirm_password = fields.String(
        required=True,
        error_messages={"required": "Please confirm your new password."},
    )


class DeleteAccountSchema(Schema):
    current_password = fields.String(
        required=True,
        error_messages={"required": "Enter your password to confirm account deletion."},
    )

# ------------------------------------------------------------
# DELIVERY (checkout)
# ------------------------------------------------------------

# The 36 states plus the Federal Capital Territory. The shop sells in
# naira and delivers within Nigeria only, so "state" is a fixed list, not
# free text: no typos ("Lagoss"), and admins can group or filter by it
# reliably. The checkout form gets this list from the API
# (GET /purchases/delivery-options), so there's one source of truth.
NIGERIAN_STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue",
    "Borno", "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu",
    "Federal Capital Territory", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano",
    "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun",
    "Ondo", "Osun", "Oyo", "Plateau", "Rivers", "Sokoto", "Taraba", "Yobe",
    "Zamfara",
)

# After the country code, a Nigerian mobile number is 10 digits starting
# 70, 80, 81, 90 or 91 (MTN, Glo, Airtel, 9mobile...).
_NG_MOBILE_REST = re.compile(r"^[789][01]\d{8}$")


def normalize_nigerian_phone(raw):
    """Returns the number as +234XXXXXXXXXX, or None if it isn't a valid
    Nigerian mobile number.

    Customers type numbers many ways: "0803 123 4567", "08031234567",
    "+234 803 123 4567", "234-803-123-4567". Storing ONE form means the
    admin page shows them consistently, a tel: link always dials, and a
    future SMS integration can use them as-is.
    """
    digits = re.sub(r"[\s\-().]", "", raw or "")
    if digits.startswith("+234"):
        rest = digits[4:]
    elif digits.startswith("234") and len(digits) == 13:
        rest = digits[3:]
    elif digits.startswith("0") and len(digits) == 11:
        rest = digits[1:]
    else:
        return None
    return f"+234{rest}" if _NG_MOBILE_REST.match(rest) else None


class NigerianPhone(fields.String):
    """Validates AND normalises in one step, like NormalizedEmail."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        normalized = normalize_nigerian_phone(value)
        if normalized is None:
            raise ValidationError("Enter a valid Nigerian mobile number, e.g. 0803 123 4567.")
        return normalized


class TrimmedString(fields.String):
    """Text that's trimmed BEFORE it's checked, so "   " can't pass as a
    3-character name.

    Required fields: blank (or missing) means "X is required."
    Optional fields: blank becomes None, meaning "not given".
    Length is checked here, after trimming, rather than with
    validate.Length, which would also run on that None and crash.
    """

    def __init__(self, *, label, max_len, min_len=1, optional=False, **kwargs):
        self.label, self.min_len, self.max_len, self.optional = label, min_len, max_len, optional
        if optional:
            kwargs.setdefault("load_default", None)
            kwargs.setdefault("allow_none", True)
        else:
            kwargs["required"] = True
            kwargs.setdefault("error_messages", {"required": f"{label} is required."})
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = (super()._deserialize(value, attr, data, **kwargs) or "").strip()
        if not value:
            if self.optional:
                return None
            raise ValidationError(f"{self.label} is required.")
        if not self.min_len <= len(value) <= self.max_len:
            raise ValidationError(
                f"{self.label} must be {self.max_len} characters or fewer." if self.optional
                else f"{self.label} must be between {self.min_len} and {self.max_len} characters."
            )
        return value


class DeliverySchema(Schema):
    """Validates the delivery block sent with POST /cart/checkout."""
    recipient_name = TrimmedString(label="Recipient name", min_len=2, max_len=100)
    phone = NigerianPhone(required=True, error_messages={"required": "Phone number is required."})
    address_line1 = TrimmedString(label="Address", min_len=5, max_len=200)
    address_line2 = TrimmedString(label="Address line 2", max_len=200, optional=True)
    city = TrimmedString(label="City / town", min_len=2, max_len=100)
    state = fields.String(
        required=True,
        validate=validate.OneOf(NIGERIAN_STATES, error="Choose a state from the list."),
        error_messages={"required": "State is required."},
    )
    notes = TrimmedString(label="Delivery notes", max_len=300, optional=True)
