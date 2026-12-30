import hmac
import os

from flask import Blueprint, jsonify, request
from sqlalchemy import text
from app.extensions import db

health_bp = Blueprint("health", __name__)


# ------------------------------------------------------------
# GET /health - liveness + DB connectivity check.
#
# Deliberately has NO @jwt_required() - deployment platforms and
# uptime monitors hit this anonymously, often before the app has
# ever seen a real user. It should never require auth.
#
# Checks the DB with a trivial query rather than just returning
# 200 unconditionally - a process that's "up" but can't reach its
# database is not actually healthy, and you want that to show up
# here before a real user hits it.
# ------------------------------------------------------------
@health_bp.route("", methods=["GET"])
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception:
        return jsonify({"status": "error", "database": "unreachable"}), 503


# ------------------------------------------------------------
# GET /api/health/cron/expire-orders: for a host's scheduler (Vercel
# Cron) to release stock held by unpaid orders, where no long-running
# process exists to run the timer in services/background.py. Requests
# to the shop run the same check, so this is a backstop.
#
# Vercel Cron sends "Authorization: Bearer $CRON_SECRET"; without that
# secret configured the endpoint is closed.
# ------------------------------------------------------------
@health_bp.route("/cron/expire-orders", methods=["GET"])
def cron_expire_orders():
    secret = os.environ.get("CRON_SECRET", "")
    sent = request.headers.get("Authorization", "")
    if not secret or not hmac.compare_digest(sent, f"Bearer {secret}"):
        return jsonify({"message": "Not found."}), 404
    from app.services.payments import release_expired_holds
    return jsonify({"released": release_expired_holds()}), 200
