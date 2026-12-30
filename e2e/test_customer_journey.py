"""A shopper's whole visit, in a real browser, at desktop and phone
sizes: browse, search, choose an option, cart, promo code, sign up,
check out, a declined then a successful (simulated) payment, the order
in their account, wishlist and compare."""
import time


def test_browse_search_and_filter(session):
    s, page = session, session.page
    s.go("/", ".hero")
    s.go("/shop", ".pcard")
    s.go("/category/audio?sort=price-asc", ".pcard")
    prices = page.eval_on_selector_all(
        ".pcard", "cards => cards.map(c => Number(c.querySelector('.price').textContent.replace(/[^0-9]/g, '')))")
    assert len(prices) > 1 and prices == sorted(prices)

    s.go("/")
    if s.mobile:
        page.click("[data-focus-search]")
    page.fill("#site-search", "nim")
    page.wait_for_selector(".search-opt")
    assert "Nimbus" in page.inner_text("#search-panel")
    page.keyboard.press("Escape")

    s.go("/shop?q=zzzznothing", ".empty")
    s.go("/product/no-such-product")
    assert "can’t find that page" in page.inner_text("main")
    s.expect_only((404, "/product/no-such-product"))


def test_cart_checkout_and_order(session):
    s, page = session, session.page

    # A product with options can't be added until one is chosen.
    s.go("/product/kestrel-one", "[data-add-btn]")
    page.click("[data-add-btn]")
    page.wait_for_selector("[data-option-error]:not([hidden])")
    page.check(".option:nth-child(2) input", force=True)
    page.click("[data-add-btn]")
    page.wait_for_selector("#cart-drawer.is-open .line")
    page.click("#cart-drawer [data-close]")

    s.go("/product/lumen-view-27-4k", "[data-add-btn]")
    page.click("[data-add-btn]")
    page.wait_for_selector("#cart-drawer.is-open .line >> nth=1")

    # Cart: a bad promo code is refused with a reason, a good one applies.
    s.go("/cart", ".split")
    page.fill("#coupon", "nope")
    page.click("[data-coupon-form] button")
    page.wait_for_selector("[data-coupon-form] .error")
    page.fill("#coupon", "welcome10")
    page.click("[data-coupon-form] button")
    page.wait_for_selector(".coupon-applied")

    # Checkout needs an account: sign-up validates, then returns here.
    page.goto(s.base + "/checkout")
    page.wait_for_url("**/login?next=*")
    page.click("text=Create an account")
    page.wait_for_url("**/register*")
    page.fill("#email", f"shopper{time.time_ns()}@example.com")
    page.fill("#password", "short")
    page.click("button[type=submit]")
    page.wait_for_selector("[data-error-for=password]:not([hidden])")
    page.fill("#password", "A-long-enough-phrase-42")
    page.click("button[type=submit]")
    page.wait_for_url("**/checkout")
    page.wait_for_selector("[data-delivery]")

    page.click("[data-delivery] button[type=submit]")
    page.wait_for_selector("[data-error-for=recipient_name]:not([hidden])")
    page.fill("#f-recipient_name", "Ada Obi")
    page.fill("#f-phone", "0803 123 4567")
    page.select_option("#f-state", "Lagos")
    page.fill("#f-address_line1", "12 Allen Avenue")
    page.fill("#f-city", "Ikeja")
    page.click("[data-delivery] button[type=submit]")
    page.wait_for_selector("[data-method]:visible")
    page.click("input[value=express]", force=True)
    page.click("[data-method] button[type=submit]")
    page.wait_for_selector("[data-place]:visible")
    s.assert_fits()

    # The payment page says plainly that it is simulated.
    page.click("[data-place]")
    page.wait_for_url("**/checkout/demo-payment*")
    page.wait_for_selector("[data-outcome]")
    assert "simulated" in page.inner_text("main").lower()
    assert page.locator("input[type=password], input[autocomplete^=cc-]").count() == 0
    page.click("[data-outcome=failed]")
    page.wait_for_url("**/checkout/complete*")
    page.wait_for_selector("[data-retry-pay]")
    page.click("[data-retry-pay]")
    page.wait_for_selector("[data-outcome]")
    page.click("[data-outcome=success]")
    page.wait_for_url("**/checkout/complete*")
    page.wait_for_selector(".status-mark")

    page.click("text=View order")
    page.wait_for_selector(".panel")
    order = page.inner_text("main")
    assert "Kestrel One" in order and "Lumen View 27 4K" in order and "WELCOME10" in order
    assert "simulated" in order.lower()
    s.assert_fits()

    s.go("/account/orders", ".order-card")
    s.go("/cart", ".empty")          # the cart was emptied by the order
    s.expect_only((400, "/api/cart/quote"), (400, "/api/auth/register"), (400, "/api/purchases"),
                  (422, "/api/"), (401, "/api/auth/"))


def test_wishlist_compare_and_theme(session):
    s, page = session, session.page
    for slug in ("nimbus-air-14", "nimbus-pro-16"):
        s.go("/product/" + slug, ".buy [data-compare]")
        page.click(".buy [data-compare]")
    s.go("/compare", ".compare-table")
    assert "Nimbus Air 14" in page.inner_text(".compare-table") and "Nimbus Pro 16" in page.inner_text(".compare-table")

    s.go("/", "[data-recent]:not([hidden])")     # recently viewed appears on the homepage

    # The wishlist belongs to an account: signed out, the heart offers to sign you in.
    s.go("/product/nimbus-air-14", ".buy [data-wish]")
    page.click(".buy [data-wish]")
    page.wait_for_selector(".toast a:has-text('Sign in')")
    assert page.get_attribute(".buy [data-wish]", "aria-pressed") != "true"

    page.evaluate("localStorage.setItem('ts.theme', 'dark')")
    s.go("/", ".hero")
    assert page.get_attribute("html", "data-theme") == "dark"
    s.expect_only((401, "/api/"))
