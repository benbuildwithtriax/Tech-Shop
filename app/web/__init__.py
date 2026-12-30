"""Server-rendered pages.

The storefront (home, listings, product pages) is rendered here with
real content in the HTML, so it is fast, indexable and works as plain
links. Nothing on these pages depends on who is looking: the signed-in
state, cart and wishlist are filled in by JavaScript from the JSON API.
That keeps every public page safe to cache at the CDN.

Account, checkout and admin pages are thin shells; their data comes
from the API, which is where authentication and authorisation live.
"""
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlencode

from flask import (Blueprint, Response, abort, current_app, g, redirect, render_template, request, url_for)
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

from app.extensions import db
from app.models.brand import Brand
from app.models.category import Category
from app.models.item import Item
from app.models.user import User
from app.services import catalog
from app.services.payments import release_expired_holds
from app.services.pricing import delivery_estimate
from app.services.settings import get_settings
from app.utils.decorators import ADMIN_VIEW_ROLES

web_bp = Blueprint("web", __name__)

SITE_NAME = "Tech Shop"
SITE_TAGLINE = "Technology, considered."
SITE_DESCRIPTION = ("Tech Shop is an online technology store: laptops, phones, audio, gaming and "
                    "accessories, with fast delivery across Nigeria and secure checkout.")

# Public pages are identical for every visitor, so the CDN may serve one
# copy to everyone for a minute and refresh it in the background.
PUBLIC_CACHE = "public, max-age=0, s-maxage=60, stale-while-revalidate=300"
PRIVATE_CACHE = "private, no-cache"


def _asset_version():
    """Changes on every deploy (or server start), so browsers fetch new
    CSS/JS immediately while caching each version for a long time."""
    return (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "")[:10] or current_app.config.setdefault(
        "_ASSET_VERSION", format(int(datetime.now(timezone.utc).timestamp()), "x"))


def _absolute(path):
    return f"{current_app.config['SITE_URL']}{path}"


def _page(template, *, cache=PUBLIC_CACHE, status=200, **context):
    response = current_app.make_response((render_template(template, **context), status))
    response.headers["Cache-Control"] = cache
    return response


def _viewer():
    """The signed-in user for THIS page request, or None. Used only to
    keep customers out of the admin shell; it is not the security
    boundary (the API is). An expired access token reads as "unknown",
    and the page's script refreshes the session and decides."""
    try:
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
    except Exception:
        return None
    return db.session.get(User, int(identity)) if identity is not None else None


# ---------- template helpers ----------
@web_bp.app_template_filter("naira")
def naira(value):
    return f"₦{int(value or 0):,}"


@web_bp.app_template_filter("jsonld")
def jsonld(value):
    # "</" can't appear inside a <script> block; escaping it keeps
    # product text from ever closing the tag early.
    from markupsafe import Markup
    return Markup(json.dumps(value, ensure_ascii=False).replace("</", "<\\/"))


@web_bp.app_context_processor
def _globals():
    def url_with(**changes):
        """The current listing URL with some query parameters changed
        (None removes one). Changing any filter returns to page 1."""
        params = request.args.to_dict(flat=False)
        if "page" not in changes:
            params.pop("page", None)
        for key, value in changes.items():
            if value is None or value == "" or value == []:
                params.pop(key, None)
            else:
                params[key] = value if isinstance(value, list) else [str(value)]
        query = urlencode([(k, v) for k, values in params.items() for v in values])
        return f"{request.path}?{query}" if query else request.path

    if "nav" not in g:
        g.nav = catalog.navigation()
    config = current_app.config
    return {
        "site_name": SITE_NAME,
        "site_tagline": SITE_TAGLINE,
        "site_description": SITE_DESCRIPTION,
        "site_url": config["SITE_URL"],
        "settings": get_settings(),
        "nav": g.nav,
        "demo_mode": config["DEMO_MODE"],
        "payment_provider": config["PAYMENT_PROVIDER"],
        "asset_v": _asset_version(),
        "canonical_url": _absolute(request.path),
        "current_year": datetime.now(timezone.utc).year,
        "url_with": url_with,
        "sorts": catalog.SORTS,
    }


# ---------- storefront ----------
@web_bp.route("/")
def home():
    release_expired_holds()
    return _page(
        "store/home.html",
        featured=catalog.featured(8),
        deals=catalog.deals(4),
        new_arrivals=catalog.new_arrivals(8),
        bestsellers=catalog.bestsellers(8),
        structured=[
            {"@context": "https://schema.org", "@type": "Organization", "name": SITE_NAME,
             "url": _absolute("/"), "logo": _absolute("/static/img/logo-mark.svg")},
            {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": _absolute("/"),
             "potentialAction": {"@type": "SearchAction",
                                 "target": _absolute("/shop") + "?q={search_term_string}",
                                 "query-input": "required name=search_term_string"}},
        ],
    )


def _listing(*, title, heading, intro=None, fixed=None, crumbs=(), meta_description=None, eyebrow=None):
    """Renders a product listing. `fixed` pins filters that come from the
    URL path (a category or brand page) so they can't be removed."""
    release_expired_holds()
    filters = catalog.parse_filters(request.args)
    filters.update(fixed or {})
    result = catalog.search_products(filters)
    active_count = sum([
        bool(filters["brands"]) and "brands" not in (fixed or {}),
        bool(filters["category"]) and "category" not in (fixed or {}),
        filters["min_price"] is not None or filters["max_price"] is not None,
        filters["in_stock"], filters["on_sale"] and "on_sale" not in (fixed or {}), bool(filters["rating"]),
    ])
    # Filtered, sorted and deep pages are variations of one page: point
    # search engines at the clean URL, and keep thin variations out.
    has_params = any(k for k in request.args if k not in ("q",))
    return _page(
        "store/listing.html",
        title=title, heading=heading, intro=intro, eyebrow=eyebrow, crumbs=crumbs,
        meta_description=meta_description or intro,
        filters=filters, fixed=fixed or {}, result=result, active_count=active_count,
        noindex=has_params or bool(filters["q"]),
    )


@web_bp.route("/shop")
def shop():
    q = (request.args.get("q") or "").strip()
    if q:
        return _listing(title=f"Search: {q}", heading=f"Results for “{q}”", eyebrow="Search",
                        crumbs=[("Shop", "/shop")])
    return _listing(title="Shop all technology", heading="All products", eyebrow="Shop",
                    intro="Every product we stock, in one place. Filter by category, brand, price and rating.")


@web_bp.route("/search")
def search_redirect():
    return redirect(url_for("web.shop", **request.args), code=301)


@web_bp.route("/deals")
def deals():
    return _listing(title="Deals and offers", heading="Deals", eyebrow="Offers", fixed={"on_sale": True},
                    intro="Current price drops across the store. Savings are shown against each product's usual price.")


@web_bp.route("/category/<slug>")
def category(slug):
    cat = Category.query.filter_by(slug=slug).first_or_404()
    return _listing(title=cat.name, heading=cat.name, eyebrow="Category", fixed={"category": cat.slug},
                    intro=cat.description, crumbs=[("Shop", "/shop")],
                    meta_description=cat.description or f"Shop {cat.name} at {SITE_NAME}.")


@web_bp.route("/brand/<slug>")
def brand(slug):
    b = Brand.query.filter_by(slug=slug).first_or_404()
    return _listing(title=b.name, heading=b.name, eyebrow="Brand", fixed={"brands": [b.slug]},
                    intro=b.description, crumbs=[("Shop", "/shop")],
                    meta_description=b.description or f"Shop {b.name} products at {SITE_NAME}.")


@web_bp.route("/product/<slug>")
def product(slug):
    release_expired_holds()
    item = catalog.find_item(slug)
    if item is None:
        abort(404)
    if item.slug and slug != item.slug:   # reached by numeric id: send to the real address
        return redirect(item.url, code=301)

    data = catalog.serialize_items([item])[0]
    data.update(images=[img.to_dict() for img in item.images] or [{"id": 0, "image_url": data["image_url"]}],
                variants=[v.to_dict() for v in item.active_variants], specs=item.specs)

    offer = {
        "@type": "Offer", "priceCurrency": "NGN", "price": item.price, "url": _absolute(item.url),
        "availability": "https://schema.org/InStock" if item.stock > 0 else "https://schema.org/OutOfStock",
        "itemCondition": "https://schema.org/NewCondition",
    }
    structured = {
        "@context": "https://schema.org", "@type": "Product", "name": item.name,
        "description": item.description or item.name, "sku": item.sku or str(item.id),
        "image": [_absolute(i["image_url"]) if i["image_url"].startswith("/") else i["image_url"]
                  for i in data["images"]],
        "offers": offer,
    }
    if item.brand:
        structured["brand"] = {"@type": "Brand", "name": item.brand.name}
    if data["review_count"]:
        structured["aggregateRating"] = {"@type": "AggregateRating", "ratingValue": data["rating_avg"],
                                         "reviewCount": data["review_count"]}
    crumbs = [("Shop", "/shop")]
    if item.category and item.category.slug:
        crumbs.append((item.category.name, f"/category/{item.category.slug}"))
    breadcrumbs = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [{"@type": "ListItem", "position": n, "name": name, "item": _absolute(path)}
                            for n, (name, path) in enumerate([("Home", "/")] + crumbs + [(item.name, item.url)], 1)],
    }
    return _page(
        "store/product.html",
        item=data, crumbs=crumbs,
        related=catalog.related(item, 4),
        bought_together=catalog.frequently_bought_with(item, 3),
        delivery={"standard": delivery_estimate("standard"), "express": delivery_estimate("express")},
        structured=[structured, breadcrumbs],
    )


# ---------- cart, checkout, account (shells; data comes from the API) ----------
def _shell(template, **context):
    return _page(template, cache=PRIVATE_CACHE, **context)


@web_bp.route("/cart")
def cart():
    return _shell("store/cart.html")


@web_bp.route("/checkout")
def checkout():
    return _shell("store/checkout.html")


@web_bp.route("/checkout/demo-payment")
def demo_payment():
    if current_app.config["PAYMENT_PROVIDER"] != "demo":
        abort(404)
    return _shell("store/demo_payment.html")


@web_bp.route("/checkout/complete")
def checkout_complete():
    return _shell("store/checkout_complete.html")


@web_bp.route("/wishlist")
def wishlist():
    return _shell("account/wishlist.html")


@web_bp.route("/compare")
def compare():
    return _shell("store/compare.html")


@web_bp.route("/account")
def account():
    return _shell("account/profile.html")


@web_bp.route("/account/orders")
def account_orders():
    return _shell("account/orders.html")


@web_bp.route("/account/orders/<order_id>")
def account_order(order_id):
    return _shell("account/order.html", order_id=order_id)


@web_bp.route("/login")
def login():
    return _shell("auth/login.html", mode="login")


@web_bp.route("/register")
def register():
    return _shell("auth/login.html", mode="register")


@web_bp.route("/forgot-password")
def forgot_password():
    return _shell("auth/forgot.html")


@web_bp.route("/reset-password")
def reset_password():
    return _shell("auth/reset.html")


@web_bp.route("/verify-email")
def verify_email():
    return _shell("auth/verify.html")


# ---------- information ----------
INFO_PAGES = {
    "about": ("About Tech Shop", "Who we are and how we choose what we sell."),
    "help": ("Help and delivery", "Delivery times and fees, returns, payments and how to reach us."),
    "privacy": ("Privacy", "What we collect, why, and the choices you have."),
    "terms": ("Terms of sale", "The terms that apply when you order from Tech Shop."),
}


@web_bp.route("/<any(about, help, privacy, terms):page>")
def info(page):
    title, description = INFO_PAGES[page]
    return _page(f"info/{page}.html", title=title, meta_description=description)


# ---------- admin (shell; every number and action goes through the admin API) ----------
ADMIN_PAGES = {
    "dashboard": "Dashboard", "products": "Products", "product": "Product", "orders": "Orders",
    "order": "Order", "customers": "Customers", "customer": "Customer", "inventory": "Inventory",
    "analytics": "Analytics", "catalog": "Categories and brands", "promotions": "Promo codes",
    "settings": "Settings",
}


def _admin(page, **context):
    viewer = _viewer()
    # A signed-in customer gets the same 404 as a page that doesn't
    # exist. Visitors with no (or an expired) session get the shell,
    # whose script signs them in or sends them to the login page.
    if viewer is not None and viewer.role not in ADMIN_VIEW_ROLES:
        abort(404)
    response = _shell("admin/page.html", admin_page=page, admin_title=ADMIN_PAGES[page], **context)
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@web_bp.route("/admin")
def admin_dashboard():
    return _admin("dashboard")


@web_bp.route("/admin/<any(products, orders, customers, inventory, analytics, catalog, promotions, settings):page>")
def admin_section(page):
    return _admin(page)


@web_bp.route("/admin/products/new")
def admin_product_new():
    return _admin("product", record_id="new")


@web_bp.route("/admin/products/<int:item_id>")
def admin_product(item_id):
    return _admin("product", record_id=item_id)


@web_bp.route("/admin/orders/<order_id>")
def admin_order(order_id):
    return _admin("order", record_id=order_id)


@web_bp.route("/admin/customers/<int:user_id>")
def admin_customer(user_id):
    return _admin("customer", record_id=user_id)


# ---------- SEO ----------
@web_bp.route("/robots.txt")
def robots():
    lines = [
        "User-agent: *",
        "Disallow: /admin", "Disallow: /api/", "Disallow: /account", "Disallow: /cart", "Disallow: /checkout",
        "Disallow: /wishlist", "Disallow: /compare", "Disallow: /login", "Disallow: /register",
        "Disallow: /forgot-password", "Disallow: /reset-password", "Disallow: /verify-email",
        "", f"Sitemap: {_absolute('/sitemap.xml')}", "",
    ]
    response = Response("\n".join(lines), mimetype="text/plain")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@web_bp.route("/sitemap.xml")
def sitemap():
    urls = [("/", None), ("/shop", None), ("/deals", None)] + [(f"/{p}", None) for p in INFO_PAGES]
    urls += [(f"/category/{c.slug}", None) for c in Category.query.filter(Category.slug.isnot(None)).all()]
    urls += [(f"/brand/{b.slug}", None) for b in Brand.query.all()]
    urls += [(i.url, i.created_at) for i in Item.query.filter(Item.is_active.is_(True)).order_by(Item.id).all()]
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, modified in urls:
        lastmod = f"<lastmod>{modified.date().isoformat()}</lastmod>" if modified else ""
        body.append(f"  <url><loc>{_absolute(path)}</loc>{lastmod}</url>")
    body.append("</urlset>")
    response = Response("\n".join(body), mimetype="application/xml")
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=3600"
    return response


@web_bp.route("/favicon.ico")
def favicon():
    return redirect("/static/img/favicon.svg", code=301)


def register_web(app):
    app.register_blueprint(web_bp)
