"""The shop owner's work in a real browser: dashboard, a new product
with options, a stock adjustment, shipping and cancelling orders, a
promo code and store settings. Then the read-only demo viewer, which
must be able to look at everything and change nothing."""
import time


def test_customers_cannot_open_the_admin_area(session):
    s, page = session, session.page
    page.goto(s.base + "/register")
    page.fill("#email", f"nosy{time.time_ns()}@example.com")
    page.fill("#password", "A-long-enough-phrase-42")
    page.click("button[type=submit]")
    page.wait_for_url(s.base + "/")
    response = page.goto(s.base + "/admin")
    assert response.status == 404
    assert page.request.get(s.base + "/api/admin/customers").status == 403


def test_owner_manages_the_shop(session, admin_login):
    s, page = session, session.page
    admin_login(s)
    page.wait_for_selector(".chart svg")
    s.assert_fits()

    s.go("/admin/analytics", ".chart svg")
    with page.expect_download() as download:
        page.click("[data-export]")
    assert download.value.suggested_filename.endswith(".csv")

    # New product: validation first, then details, a picture, options.
    name = f"Test Dock {time.time_ns()}"
    s.go("/admin/products/new", "[data-details]")
    page.click("[data-details] button[type=submit]")
    page.wait_for_selector("[data-error-for=name]:not([hidden])")
    page.fill("#name", name)
    page.fill("#description", "A seven-port USB-C dock.")
    page.fill("#price", "45000")
    page.fill("#compare_at_price", "52000")
    page.fill("#stock", "9")
    page.select_option("#category_id", label="Accessories")
    page.click("[data-details] button[type=submit]")
    page.wait_for_url("**/admin/products/*")
    page.wait_for_selector("[data-add-variant]")
    page.fill("#image-url", "/static/catalog/voltic-65w-gan-charger-1.webp")
    page.click("[data-image-url] button")
    page.wait_for_selector(".image-card")
    for option, stock in (("Grey", "4"), ("Black", "6")):
        page.click("[data-add-variant]")
        row = page.locator("[data-variant]").last
        row.locator("input").nth(0).fill(option)
        row.locator("input").nth(3).fill(stock)
    page.click("[data-save-variants]")
    page.wait_for_selector("#stock[disabled]")
    assert page.input_value("#stock") == "10"          # stock is now the sum of its options
    product_url = page.locator("a:has-text('View in shop')").get_attribute("href")
    s.go(product_url, ".option")
    assert page.locator(".option").count() == 2

    # Stock: an impossible adjustment is refused, a real one is recorded.
    s.go("/admin/inventory?q=" + name.replace(" ", "+"), "[data-adjust]")
    page.click("[data-adjust]")
    page.wait_for_selector("dialog[open]")
    page.fill("#dlg-delta", "-99")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog [data-form-notice]:not([hidden]), dialog .error:not([hidden])")
    page.fill("#dlg-delta", "5")
    page.fill("#dlg-note", "Supplier delivery")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog", state="detached")
    s.go("/admin/inventory?view=history", ".table")
    assert "Supplier delivery" in page.inner_text(".table")

    # Orders: ship one with tracking, deliver it; cancel and refund another.
    s.go("/admin/orders?status=pending&payment=paid", ".table a.row-link")
    page.locator(".table a.row-link").first.click()
    page.wait_for_selector("[data-ship]")
    page.click("[data-ship]")
    page.fill("#dlg-carrier", "GIG Logistics")
    page.fill("#dlg-tracking_number", "GIG-12345")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("[data-deliver]")
    assert "GIG-12345" in page.inner_text(".admin-content")
    page.click("[data-deliver]")
    page.click("dialog button[value=ok]")
    page.wait_for_selector("[data-deliver]", state="detached")
    s.assert_fits()

    s.go("/admin/orders?status=pending&payment=paid", ".table a.row-link")
    page.locator(".table a.row-link").first.click()
    page.wait_for_selector("[data-cancel-order]")
    page.click("[data-cancel-order]")
    page.click("dialog button[value=ok]")
    page.wait_for_selector(".badge:has-text('Cancelled')")
    assert "refunded" in page.inner_text(".admin-content").lower()

    s.go("/admin/customers?sort=spend", ".table a.row-link")
    page.locator(".table a.row-link").first.click()
    page.wait_for_selector(".tiles")

    # Promo code: 150% off is refused, 15% is saved.
    s.go("/admin/promotions", "[data-new]")
    page.click("[data-new]")
    page.fill("#dlg-code", f"T{time.time_ns()}")
    page.fill("#dlg-value", "150")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog .error:not([hidden]), dialog [data-form-notice]:not([hidden])")
    page.fill("#dlg-value", "15")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog", state="detached")

    # Settings reach the storefront immediately.
    announcement = f"New arrivals weekly {time.time_ns()}"
    s.go("/admin/settings", "[data-settings]")
    page.fill("#announcement", announcement)
    page.click("[data-settings] button[type=submit]")
    page.wait_for_selector(".toast")
    s.go("/", ".announce")
    assert announcement in page.inner_text(".announce")

    # Archiving takes the product out of the shop.
    s.go("/admin/products?q=" + name.replace(" ", "+"), ".table a.cell-product")
    page.locator(".table a.cell-product").first.click()
    page.wait_for_selector("[data-archive]")
    page.click("[data-archive]")
    page.click("dialog button[value=ok]")
    page.wait_for_url("**state=archived*")
    assert page.goto(s.base + product_url).status == 404

    s.expect_only((400, "/api/admin/items"), (400, "/api/admin/inventory/adjust"), (400, "/api/admin/coupons"),
                  (404, product_url), (401, "/api/auth/"))


def test_demo_viewer_sees_everything_and_changes_nothing(session):
    s, page = session, session.page
    s.go("/login", "[data-demo-admin]")
    page.click("[data-demo-admin]")
    page.wait_for_url("**/admin")
    page.wait_for_selector(".chart svg")
    assert "Read-only demo" in page.inner_text("[data-readonly]")

    s.go("/admin/customers", ".table")
    assert "@example.com" in page.inner_text(".table")
    emails = page.eval_on_selector_all(".table .small.muted", "els => els.map(e => e.textContent)")
    assert emails and all("•" in e for e in emails)            # masked

    s.go("/admin/products", ".table a.cell-product")
    page.locator(".table a.cell-product").first.click()
    page.wait_for_selector("[data-details]")
    assert page.locator("[data-details] button[type=submit]").is_disabled()

    # The lock is on the server, not just the buttons.
    csrf = next(c["value"] for c in s.context.cookies() if c["name"] == "csrf_access_token")
    for method, path, body in (("put", "/api/admin/settings", {"announcement": "hacked"}),
                               ("post", "/api/admin/coupons", {"code": "FREE", "kind": "percent", "value": 100}),
                               ("post", "/api/admin/inventory/adjust", {"item_id": 1, "delta": 5, "reason": "restock"})):
        response = getattr(page.request, method)(s.base + path, data=body, headers={"X-CSRF-TOKEN": csrf})
        assert response.status == 403 and response.json()["code"] == "demo_read_only", path
    s.expect_only()
