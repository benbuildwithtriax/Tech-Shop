"""Sales reporting for the admin dashboard and analytics page.

Definitions used everywhere here:
- A SALE is an order that was PAID and not cancelled. Unpaid orders
  never brought money in; cancelled ones were refunded.
- REVENUE is what customers paid for goods: line totals less promo
  discounts. Delivery fees are reported separately.
- An order is dated by when it was PAID.
All money is whole naira.
"""
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func

from app.extensions import db
from app.models.category import Category
from app.models.item import Item
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.user import User

MAX_RANGE_DAYS = 366


def _sales():
    return Order.query.filter(Order.payment_status == "paid", Order.status != "cancelled")


def _between(query, start, end):
    return query.filter(Order.paid_at >= start, Order.paid_at < end)


def _revenue_expr():
    return func.coalesce(func.sum(func.coalesce(Order.subtotal_kobo, Order.amount_kobo) - Order.discount_kobo), 0)


def parse_range(start_text, end_text, default_days=30):
    """(start, end) as UTC datetimes; `end` is exclusive (the day after
    the last day shown). Bad or missing input falls back to the last
    `default_days` days."""
    today = datetime.now(timezone.utc).date()

    def _date(text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return None

    last = min(_date(end_text) or today, today)
    first = _date(start_text) or (last - timedelta(days=default_days - 1))
    if first > last:
        first = last
    if (last - first).days >= MAX_RANGE_DAYS:
        first = last - timedelta(days=MAX_RANGE_DAYS - 1)
    start = datetime.combine(first, time.min, tzinfo=timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return start, end


def totals(start, end):
    row = _between(_sales(), start, end).with_entities(
        _revenue_expr(), func.count(Order.id),
        func.coalesce(func.sum(Order.shipping_kobo), 0), func.coalesce(func.sum(Order.discount_kobo), 0),
    ).first()
    revenue, orders = int(row[0]) // 100, int(row[1])
    units = (db.session.query(func.coalesce(func.sum(Purchase.quantity), 0))
             .join(Order, Order.order_id == Purchase.order_id)
             .filter(Order.payment_status == "paid", Order.status != "cancelled",
                     Order.paid_at >= start, Order.paid_at < end).scalar())
    new_customers = (User.query.filter(User.role == "customer", User.is_deleted.is_(False),
                                       User.created_at >= start, User.created_at < end).count())
    return {
        "revenue": revenue,
        "orders": orders,
        "average_order_value": round(revenue / orders) if orders else 0,
        "units_sold": int(units or 0),
        "shipping_collected": int(row[2]) // 100,
        "discounts_given": int(row[3]) // 100,
        "new_customers": new_customers,
    }


def _change(current, previous):
    """Percent change versus the previous period; None when there is no
    previous figure to compare with (so the UI shows "n/a", not +inf%)."""
    if not previous:
        return None
    return round((current - previous) * 100 / previous, 1)


def comparison(start, end):
    """This period's totals, the previous period of the same length, and
    the percent change for each figure."""
    length = end - start
    current, previous = totals(start, end), totals(start - length, start)
    return {
        "current": current,
        "previous": previous,
        "change": {key: _change(current[key], previous[key]) for key in current},
    }


def daily_series(start, end):
    """Revenue and order count for EVERY day in the range, zeros included,
    so charts have an unbroken x-axis."""
    day = func.date(Order.paid_at)
    rows = (_between(_sales(), start, end)
            .with_entities(day, _revenue_expr(), func.count(Order.id))
            .group_by(day).all())
    by_day = {str(d)[:10]: (int(revenue) // 100, int(count)) for d, revenue, count in rows}
    series, cursor = [], start
    while cursor < end:
        key = cursor.date().isoformat()
        revenue, count = by_day.get(key, (0, 0))
        series.append({"date": key, "revenue": revenue, "orders": count})
        cursor += timedelta(days=1)
    return series


def _line_sales(start, end):
    return (db.session.query(Purchase)
            .join(Order, Order.order_id == Purchase.order_id)
            .filter(Order.payment_status == "paid", Order.status != "cancelled",
                    Order.paid_at >= start, Order.paid_at < end))


def top_products(start, end, limit=8):
    revenue = func.sum(Purchase.price_at_purchase * Purchase.quantity)
    rows = (_line_sales(start, end)
            .with_entities(Purchase.item_id, func.max(Purchase.item_name), func.sum(Purchase.quantity), revenue)
            .group_by(Purchase.item_id).order_by(revenue.desc()).limit(limit).all())
    items = {i.id: i for i in Item.query.filter(Item.id.in_([r[0] for r in rows if r[0]])).all()} if rows else {}
    return [{
        "item_id": item_id,
        "name": name,
        "units": int(units),
        "revenue": int(rev),
        "image_url": items[item_id].get_image_url() if item_id in items else None,
        "stock": items[item_id].stock if item_id in items else None,
    } for item_id, name, units, rev in rows]


def sales_by_category(start, end):
    revenue = func.sum(Purchase.price_at_purchase * Purchase.quantity)
    # Grouped on the nullable column itself (the "Uncategorized" label is
    # applied in Python): PostgreSQL treats two bound-parameter copies of
    # a COALESCE(...) as different expressions and rejects the GROUP BY.
    rows = (_line_sales(start, end)
            .outerjoin(Item, Item.id == Purchase.item_id)
            .outerjoin(Category, Category.id == Item.category_id)
            .with_entities(Category.name, revenue, func.sum(Purchase.quantity))
            .group_by(Category.name).order_by(revenue.desc()).all())
    return [{"category": name or "Uncategorized", "revenue": int(rev), "units": int(units)}
            for name, rev, units in rows]


def sales_by_state(start, end, limit=8):
    rows = (_between(_sales(), start, end).filter(Order.state.isnot(None))
            .with_entities(Order.state, _revenue_expr(), func.count(Order.id))
            .group_by(Order.state).order_by(_revenue_expr().desc()).limit(limit).all())
    return [{"state": state, "revenue": int(rev) // 100, "orders": int(count)} for state, rev, count in rows]


def order_pipeline():
    """How many orders sit at each stage right now (not range-bound: this
    is the to-do list)."""
    paid = dict(Order.query.filter(Order.payment_status == "paid")
                .with_entities(Order.status, func.count(Order.id)).group_by(Order.status).all())
    awaiting = Order.query.filter(Order.payment_status == "awaiting_payment").count()
    refunds_failed = Order.query.filter(Order.refund_status == "failed").count()
    return {
        "awaiting_payment": awaiting,
        "to_ship": paid.get("pending", 0),
        "shipped": paid.get("shipped", 0),
        "delivered": paid.get("fulfilled", 0),
        "cancelled": paid.get("cancelled", 0),
        "refunds_failed": refunds_failed,
    }
