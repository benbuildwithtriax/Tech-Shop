import os
import time

from flask import Flask, jsonify, g, render_template, request
from sqlalchemy.pool import NullPool
from werkzeug.exceptions import HTTPException

from app.config import Config, STATIC_DIR, validate_config
from app.extensions import db, jwt, ma, cors, limiter, migrate
from app.logging_config import configure_logging
from app.security import configure_proxy, configure_security_headers

API_PREFIX = "/api"


def configure_database_engine(app):
    """Connection settings that depend on WHICH database is configured.

    Runs after config overrides (so tests can point at either database)
    and before db.init_app(), which is when the engine gets created.
    """
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    # Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs
    # the driver named. Accept all three spellings.
    for prefix in ("postgres://", "postgresql://"):
        if uri.startswith(prefix):
            uri = "postgresql+psycopg://" + uri[len(prefix):]
            app.config["SQLALCHEMY_DATABASE_URI"] = uri
    if not uri.startswith("postgresql"):
        return  # SQLite needs nothing here (its foreign-key PRAGMA lives in extensions.py)

    options = dict(app.config.get("SQLALCHEMY_ENGINE_OPTIONS", {}))
    # Timestamps are stored as UTC in plain TIMESTAMP columns. psycopg
    # converts timezone-aware datetimes into the SERVER's time zone
    # before storing them. Pinning each session to UTC makes the stored
    # value always the true UTC time, whatever the server's setting.
    connect_args = dict(options.get("connect_args", {}))
    connect_args["options"] = "-c timezone=utc"
    options["connect_args"] = connect_args
    if os.environ.get("VERCEL"):
        # Serverless: each function instance handles one request at a
        # time and may be frozen at any moment, so a connection pool
        # inside it only strands connections. Open one per request and
        # let the database's own pooler (PgBouncer / Neon's pooled
        # endpoint) do the pooling.
        options["poolclass"] = NullPool
    else:
        # A pooled connection can die when PostgreSQL restarts or a
        # firewall drops it after idling. pre_ping checks each one
        # before use and silently reconnects.
        options.setdefault("pool_pre_ping", True)
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = options


def create_app(config_overrides=None):
    """Builds the Flask app.

    config_overrides: optional dict applied on top of Config BEFORE any
    extension is initialized. The order matters: Flask-SQLAlchemy reads
    SQLALCHEMY_DATABASE_URI once, inside db.init_app(), so any later
    change is silently ignored. This is how the test suite points the
    app at a throwaway database.
    """
    app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    # Fail fast on unsafe production settings (see validate_config).
    validate_config(app.config)

    configure_database_engine(app)

    configure_logging(app)

    # Before the limiter: it must see the REAL client IP, which ProxyFix
    # recovers from X-Forwarded-For when the app sits behind a proxy.
    configure_proxy(app)
    configure_security_headers(app)

    db.init_app(app)
    jwt.init_app(app)
    ma.init_app(app)
    if app.config["ALLOWED_ORIGINS"]:
        cors.init_app(app, origins=app.config["ALLOWED_ORIGINS"], supports_credentials=True,
                      resources={rf"{API_PREFIX}/*": {}})
    limiter.init_app(app)
    migrate.init_app(app, db)

    from app import models as _models  # noqa: F401  (registers every table with SQLAlchemy)
    from app.models.user import User
    from app.models.revoked_token import RevokedToken

    # Runs on EVERY request carrying a token, access or refresh. A token
    # is rejected if any of these hold:
    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(jwt_header, jwt_payload):
        # 1. its user no longer exists or deleted their account,
        user = db.session.get(User, int(jwt_payload["sub"]))
        if not user or user.is_deleted:
            return True
        # 2. it predates a password change/reset ("log out everywhere"),
        if user.token_version != jwt_payload.get("token_version"):
            return True
        # 3. or this specific session was logged out ("log out here").
        return RevokedToken.query.filter_by(jti=jwt_payload["jti"]).first() is not None

    @jwt.unauthorized_loader
    def missing_token_callback(reason):
        return jsonify({"message": "Authentication required. Please log in."}), 401

    @jwt.invalid_token_loader
    def invalid_token_callback(reason):
        return jsonify({"message": "Invalid session. Please log in again."}), 401

    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return jsonify({"message": "Your session has expired. Please log in again."}), 401

    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        return jsonify({"message": "Your session is no longer valid. Please log in again."}), 401

    @app.before_request
    def _start_timer():
        g._start_time = time.time()

    @app.after_request
    def _log_request(response):
        # Uptime pings and static files don't need a log line each.
        if request.path.startswith(("/api/health", "/static/")):
            return response

        user_id = None
        try:
            from flask_jwt_extended import get_jwt_identity
            user_id = get_jwt_identity()
        except Exception:
            pass  # no verified JWT on this request: expected on public routes

        app.logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": round((time.time() - g.get("_start_time", time.time())) * 1000, 2),
                "remote_addr": request.remote_addr,
                "user_id": user_id,
            },
        )
        return response

    def _wants_json():
        return request.path.startswith(API_PREFIX + "/")

    @app.errorhandler(413)
    def _file_too_large(e):
        return jsonify({"message": "File too large. Maximum size is 4MB."}), 413

    @app.errorhandler(404)
    def _not_found(e):
        if _wants_json():
            return jsonify({"message": "Not found."}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(429)
    def _too_many(e):
        return jsonify({"message": "Too many attempts. Please wait a moment and try again."}), 429

    @app.errorhandler(Exception)
    def _log_unhandled_exception(e):
        if isinstance(e, HTTPException):
            if _wants_json():
                return jsonify({"message": e.description or e.name}), e.code
            return e
        db.session.rollback()   # never leave a broken transaction for the next request
        app.logger.error(
            "unhandled_exception",
            exc_info=e,
            extra={"method": request.method, "path": request.path},
        )
        if _wants_json():
            return jsonify({"message": "Something went wrong. Please try again."}), 500
        return render_template("errors/500.html"), 500

    # ---------- JSON API, all under /api ----------
    from app.routes.auth import auth_bp
    from app.routes.items import items_bp, catalog_bp
    from app.routes.admin import admin_bp
    from app.routes.purchases import purchases_bp
    from app.routes.cart import cart_bp
    from app.routes.categories import categories_bp, brands_bp
    from app.routes.health import health_bp
    from app.routes.reviews import reviews_bp
    from app.routes.profile import profile_bp
    from app.routes.wishlist import wishlist_bp
    from app.routes.payments import payments_bp
    from app.routes.newsletter import newsletter_bp

    for blueprint, prefix in (
        (auth_bp, "/auth"), (items_bp, "/items"), (catalog_bp, "/catalog"), (admin_bp, "/admin"),
        (purchases_bp, "/purchases"), (cart_bp, "/cart"), (categories_bp, "/categories"),
        (brands_bp, "/brands"), (health_bp, "/health"), (wishlist_bp, "/wishlist"),
        (payments_bp, "/payments"), (newsletter_bp, "/newsletter"), (reviews_bp, ""), (profile_bp, ""),
    ):
        app.register_blueprint(blueprint, url_prefix=API_PREFIX + prefix)

    # ---------- Server-rendered pages ----------
    from app.web import register_web
    register_web(app)

    # ---------- Commands ----------
    # `flask expire-orders`: releases stock held by unpaid orders past
    # their hold. Requests also run the same check, so a scheduler is a
    # backstop, not a single point of failure.
    @app.cli.command("expire-orders")
    def expire_orders_command():
        from app.services.payments import release_expired_holds
        released = release_expired_holds()
        print(f"Released {released} expired unpaid order(s).")

    from app.services.seed import register_seed_commands
    register_seed_commands(app)

    return app
