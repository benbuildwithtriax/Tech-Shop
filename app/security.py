from werkzeug.middleware.proxy_fix import ProxyFix


def configure_proxy(app):
    """Trusts X-Forwarded-* headers from TRUSTED_PROXY_COUNT proxies.

    Only enabled when the setting is above 0 (see Config for why trusting
    these headers without a real proxy in front would be a hole). Once
    enabled, request.remote_addr is the real client IP, which is what
    Flask-Limiter keys on, and request.scheme reflects the original
    https:// even though the proxy talks plain HTTP to the app.
    """
    hops = app.config["TRUSTED_PROXY_COUNT"]
    if hops > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)


# Sent on EVERY response.
_SECURITY_HEADERS = {
    # Browsers must trust the Content-Type we send and not "sniff" a
    # different one. This matters most for uploaded images: a file served
    # as image/png can never be reinterpreted as HTML or script.
    "X-Content-Type-Options": "nosniff",
    # No other site may put our pages or API responses in a frame
    # (clickjacking). frame-ancestors is the modern form;
    # X-Frame-Options covers older browsers.
    "X-Frame-Options": "DENY",
    # Don't leak full URLs (which can include ids/tokens) to other sites.
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(self)",
}

# JSON, images and everything else that isn't a page: needs NO permission
# to load anything. If such a response were ever misinterpreted as a
# page, it could do nothing.
_API_CSP = "default-src 'none'; frame-ancestors 'none'"

# Pages: only our own scripts, styles and fonts. No inline script or
# style is allowed, so a stored-XSS payload that slipped past escaping
# still couldn't run. Images may come from https (admins can attach
# product images by URL, and uploads may live in object storage).
_PAGE_CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: https:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


def configure_security_headers(app):
    @app.after_request
    def _add_security_headers(response):
        for header, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        is_page = (response.mimetype or "").startswith("text/html")
        response.headers.setdefault("Content-Security-Policy", _PAGE_CSP if is_page else _API_CSP)

        # HSTS: tells browsers "only ever use HTTPS for this host," for a
        # year. Sent only in production with Secure cookies, which implies
        # HTTPS is set up. Sending it from a plain-HTTP dev server would
        # make localhost unreachable over http:// in that browser.
        if app.config["APP_ENV"] == "production" and app.config["JWT_COOKIE_SECURE"]:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        return response
