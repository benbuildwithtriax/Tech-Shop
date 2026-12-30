"""The server-rendered pages: they load, carry the right metadata and
security headers, and the admin shell is not shown to customers."""
import json
import re

import pytest

from app.extensions import db
from app.models.item import Item
from tests.conftest import admin_client, make_item, register_and_login

PUBLIC_PAGES = ["/", "/shop", "/deals", "/cart", "/checkout", "/compare", "/wishlist", "/login", "/register",
                "/forgot-password", "/about", "/help", "/privacy", "/terms", "/account", "/account/orders"]


def _product_url(app, **kwargs):
    item_id = make_item(app, **kwargs)
    with app.app_context():
        return db.session.get(Item, item_id).url


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_page_renders(client, path):
    response = client.get(path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<title>" in html and "Tech Shop" in html
    assert 'lang="en"' in html and 'name="viewport"' in html


def test_html_pages_send_a_strict_content_security_policy(client):
    response = client.get("/")
    csp = response.headers["Content-Security-Policy"]
    assert "script-src 'self'" in csp and "style-src 'self'" in csp
    assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp
    assert "frame-ancestors 'none'" in csp
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", ["/", "/shop", "/help", "/login"])
def test_pages_have_no_inline_script_or_style(client, path):
    """The policy above would silently break either of these."""
    html = client.get(path).get_data(as_text=True)
    inline = [m for m in re.findall(r"<script\b([^>]*)>", html) if "src=" not in m and "application/" not in m]
    assert inline == []
    assert not re.search(r"\sstyle=\"", html)
    assert not re.search(r"\son[a-z]+=\"", html)


def test_product_page_has_metadata_and_structured_data(app, client):
    url = _product_url(app, name="Aurora Laptop", price=250000, stock=3)
    html = client.get(url).get_data(as_text=True)
    assert "<title>Aurora Laptop" in html
    assert f'<link rel="canonical" href="http://localhost{url}"' in html or f"{url}\"" in html
    assert 'property="og:title"' in html and 'property="og:image"' in html
    blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
    product = next(b for b in blocks if b.get("@type") == "Product")
    assert product["name"] == "Aurora Laptop"
    assert product["offers"]["priceCurrency"] == "NGN"
    assert product["offers"]["availability"].endswith("InStock")


def test_archived_product_page_is_not_found(app, client):
    url = _product_url(app, name="Old Thing")
    with app.app_context():
        Item.query.filter_by(name="Old Thing").one().is_active = False
        db.session.commit()
    assert client.get(url).status_code == 404


def test_unknown_page_is_a_branded_404(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    html = response.get_data(as_text=True)
    assert "We can’t find that page" in html and "noindex" in html


def test_unknown_api_route_stays_json(client):
    response = client.get("/api/no-such-route")
    assert response.status_code == 404
    assert response.is_json


def test_private_pages_are_not_indexable(client):
    for path in ("/cart", "/checkout", "/account", "/login"):
        assert "noindex" in client.get(path).get_data(as_text=True), path


def test_robots_and_sitemap(app, client):
    url = _product_url(app, name="Listed Product")
    robots = client.get("/robots.txt").get_data(as_text=True)
    assert "Disallow: /admin" in robots and "Disallow: /api/" in robots and "Sitemap: " in robots
    sitemap = client.get("/sitemap.xml")
    assert sitemap.mimetype == "application/xml"
    body = sitemap.get_data(as_text=True)
    assert f"{url}</loc>" in body and "/shop</loc>" in body
    assert "/admin" not in body and "/account" not in body


def test_search_page_shows_matches_and_escapes_the_query(app, client):
    make_item(app, name="Quiet Keyboard")
    html = client.get("/shop?q=keyboard").get_data(as_text=True)
    assert "Quiet Keyboard" in html
    html = client.get("/shop?q=%3Cscript%3Ealert(1)%3C/script%3E").get_data(as_text=True)
    assert "<script>alert(1)" not in html


def test_admin_shell_is_hidden_from_signed_in_customers(app, client):
    register_and_login(client)
    for path in ("/admin", "/admin/orders", "/admin/customers/1", "/admin/settings"):
        assert client.get(path).status_code == 404, path


def test_admin_shell_for_staff_is_never_indexed_and_holds_no_data(app):
    client = admin_client(app)
    make_item(app, name="Secret Stock Item")
    response = client.get("/admin/products")
    assert response.status_code == 200
    assert response.headers["X-Robots-Tag"] == "noindex, nofollow"
    assert "Secret Stock Item" not in response.get_data(as_text=True)   # data comes from the guarded API


def test_admin_api_refuses_visitors_and_customers(client):
    assert client.get("/api/admin/dashboard").status_code == 401
    register_and_login(client)
    assert client.get("/api/admin/dashboard").status_code == 403
    assert client.get("/api/admin/customers").status_code == 403


def test_demo_payment_page_only_exists_with_the_demo_provider(client):
    assert client.get("/checkout/demo-payment").status_code == 404


def test_no_demo_banner_outside_demo_mode(client):
    html = client.get("/").get_data(as_text=True)
    assert "demo-bar" not in html


@pytest.mark.app_config(DEMO_MODE=True, PAYMENT_PROVIDER="demo")
def test_demo_mode_labels_every_page(client):
    for path in ("/", "/cart", "/login"):
        assert "demo-bar" in client.get(path).get_data(as_text=True), path
    assert client.get("/checkout/demo-payment").status_code == 200
