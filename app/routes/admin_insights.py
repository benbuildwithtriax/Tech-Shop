"""Admin API: the dashboard and the analytics report. Every figure is
computed from the orders, products and customers in the database
(services/analytics.py); nothing is hard-coded."""
from flask import jsonify, request
from sqlalchemy.orm import joinedload

from app.models.item import Item
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.user import User
from app.routes.admin import admin_bp
from app.routes.admin_orders import _order_summary
from app.services import analytics
from app.services.catalog import serialize_items
from app.services.payments import release_expired_holds
from app.services.settings import get_settings
from app.utils.decorators import admin_view_required
from app.utils.time import as_aware_utc


def _recent_orders(limit=6):
    orders = Order.query.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).all()
    ids = [o.order_id for o in orders]
    lines_by_order = {oid: [] for oid in ids}
    if ids:
        for p in (Purchase.query.options(joinedload(Purchase.user))
                  .filter(Purchase.order_id.in_(ids)).order_by(Purchase.id).all()):
            lines_by_order[p.order_id].append(p)
    return [_order_summary(o.order_id, lines_by_order[o.order_id], o) for o in orders if lines_by_order[o.order_id]]


@admin_bp.route("/dashboard", methods=["GET"])
@admin_view_required
def dashboard():
    """Everything the dashboard shows, in one request. ?days=7|30|90."""
    release_expired_holds()
    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 30, 90) else 30
    start, end = analytics.parse_range(None, None, default_days=days)
    threshold = get_settings()["low_stock_threshold"]

    low_stock = (Item.query.filter(Item.is_active.is_(True), Item.stock <= threshold)
                 .order_by(Item.stock.asc(), Item.name).limit(6).all())
    return jsonify({
        "days": days,
        "range": {"from": start.date().isoformat(), "to": (end.date()).isoformat()},
        **analytics.comparison(start, end),
        "lifetime": {
            "customers": User.query.filter(User.role == "customer", User.is_deleted.is_(False)).count(),
            "products": Item.query.filter(Item.is_active.is_(True)).count(),
        },
        "series": analytics.daily_series(start, end),
        "pipeline": analytics.order_pipeline(),
        "recent_orders": _recent_orders(),
        "top_products": analytics.top_products(start, end, limit=5),
        "low_stock": serialize_items(low_stock),
        "low_stock_count": Item.query.filter(Item.is_active.is_(True), Item.stock <= threshold).count(),
        "low_stock_threshold": threshold,
    }), 200


@admin_bp.route("/analytics", methods=["GET"])
@admin_view_required
def analytics_report():
    """The report for ?from=YYYY-MM-DD&to=YYYY-MM-DD (inclusive, at most
    a year; defaults to the last 30 days), compared with the period of
    the same length just before it."""
    release_expired_holds()
    start, end = analytics.parse_range(request.args.get("from"), request.args.get("to"))
    last_day = as_aware_utc(end).date().fromordinal(end.date().toordinal() - 1)
    return jsonify({
        "range": {"from": start.date().isoformat(), "to": last_day.isoformat(),
                  "days": (end - start).days},
        **analytics.comparison(start, end),
        "series": analytics.daily_series(start, end),
        "top_products": analytics.top_products(start, end, limit=10),
        "by_category": analytics.sales_by_category(start, end),
        "by_state": analytics.sales_by_state(start, end),
        "pipeline": analytics.order_pipeline(),
    }), 200
