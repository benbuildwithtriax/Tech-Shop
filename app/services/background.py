"""Background jobs that run inside the API process.

For now there is one job: expiring unpaid orders on a timer, so stock
held by an abandoned checkout comes back after the 30-minute hold even
when nobody happens to load the catalog, cart or admin pages (those
requests also run the same check; this timer means expiry never waits
for traffic).

It's a plain daemon thread, deliberately small:
- No extra service (Celery, Redis, cron) to install for development.
- Safe to run in several processes at once: release_expired_holds()
  claims each order with a compare-and-set, so one order is never
  restocked twice even if two timers fire together.
- On a real server, `flask expire-orders` from the host's scheduler does
  the same job. Set ORDER_EXPIRY_INTERVAL_SECONDS=0 to turn the thread
  off there.
"""
import threading

from app.extensions import db


def run_expiry_once(app):
    """One pass of the expiry job, in its own app context and session."""
    from app.services.payments import release_expired_holds
    with app.app_context():
        try:
            released = release_expired_holds()
            if released:
                app.logger.info("expired_orders_released", extra={"count": released})
            return released
        except Exception:
            # A database hiccup must not kill the timer: log it and try
            # again on the next tick.
            db.session.rollback()
            app.logger.exception("expire_orders_job_failed")
            return 0
        finally:
            db.session.remove()   # this thread's connection goes back to the pool


def start_background_jobs(app, stop_event=None):
    """Starts the expiry timer. Returns (thread, stop_event), or None if
    it's turned off. Setting stop_event ends the thread (used by tests;
    in normal running it's a daemon and simply ends with the process)."""
    interval = app.config["ORDER_EXPIRY_INTERVAL_SECONDS"]
    if interval <= 0:
        return None
    stop_event = stop_event or threading.Event()

    def loop():
        # wait() returns True as soon as stop_event is set, otherwise it
        # times out after `interval` seconds and we do another pass.
        while not stop_event.wait(interval):
            run_expiry_once(app)

    thread = threading.Thread(target=loop, name="expire-orders", daemon=True)
    thread.start()
    app.logger.info("background_jobs_started", extra={"expiry_interval_seconds": interval})
    return thread, stop_event
