"""Storefront settings an admin can edit in the dashboard.

Defaults come from Config.STORE_DEFAULTS; a row in the `settings` table
overrides one key. Everything that needs a setting calls get_settings(),
so there is one place that knows the keys, their types and their limits.
"""
import json

from flask import current_app, g

from app.extensions import db
from app.models.setting import Setting

# key -> (type, validator message, check)
_TEXT_LIMITS = {"announcement": 140, "support_email": 120, "support_phone": 30}
_MONEY_KEYS = ("shipping_standard_fee", "shipping_express_fee", "free_shipping_threshold")


class SettingsError(Exception):
    def __init__(self, errors):
        super().__init__("Invalid settings.")
        self.errors = errors


def get_settings():
    """All settings as a dict. Cached for the length of one request, so a
    page that reads several settings runs one query."""
    cached = g.get("_store_settings")
    if cached is not None:
        return cached
    values = dict(current_app.config["STORE_DEFAULTS"])
    for row in Setting.query.all():
        if row.key in values:
            try:
                values[row.key] = json.loads(row.value)
            except ValueError:
                pass   # a corrupt row falls back to the default
    g._store_settings = values
    return values


def update_settings(changes):
    """Validates and saves the given keys. Unknown keys are refused, so a
    typo can't silently store a setting nothing reads. Commits."""
    defaults = current_app.config["STORE_DEFAULTS"]
    errors, clean = {}, {}
    for key, value in (changes or {}).items():
        if key not in defaults:
            errors[key] = "Unknown setting."
        elif key in _TEXT_LIMITS:
            if not isinstance(value, str) or len(value.strip()) > _TEXT_LIMITS[key]:
                errors[key] = f"Must be text of at most {_TEXT_LIMITS[key]} characters."
            else:
                clean[key] = value.strip()
        elif key in _MONEY_KEYS:
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100_000_000:
                errors[key] = "Must be a whole number of naira, 0 or more."
            else:
                clean[key] = value
        elif key == "low_stock_threshold":
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1000:
                errors[key] = "Must be a whole number between 0 and 1000."
            else:
                clean[key] = value
    if errors:
        raise SettingsError(errors)

    for key, value in clean.items():
        row = db.session.get(Setting, key)
        if row is None:
            db.session.add(Setting(key=key, value=json.dumps(value)))
        else:
            row.value = json.dumps(value)
    db.session.commit()
    g.pop("_store_settings", None)
    return get_settings()
