"""WSGI entry point: `wsgi:app`.

Vercel finds this file by name and serves `app` as a single function
that handles every route. Other hosts can point their WSGI server at it
too (gunicorn wsgi:app); run.py is for local development.
"""
import html
import os
import sys
import traceback


def _setup_page(problems):
    """A tiny WSGI app that answers every request with a 503 explaining
    that the deployment isn't configured. It names settings, never their
    values, and the full traceback goes to the server log."""
    items = "".join(f"<li>{html.escape(p)}</li>" for p in problems)
    body = (
        "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<meta name=\"robots\" content=\"noindex\"><title>Tech Shop: setup needed</title>"
        "<body><main><h1>Tech Shop isn&rsquo;t configured yet</h1>"
        "<p>The application refused to start. Fix the settings below in the host&rsquo;s "
        "environment variables, then redeploy. The server log has the full detail.</p>"
        f"<ul>{items}</ul></main></body></html>"
    ).encode("utf-8")

    def application(environ, start_response):
        start_response("503 Service Unavailable", [
            ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"), ("Retry-After", "120"),
            ("X-Robots-Tag", "noindex"), ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'none'"),
        ])
        return [body]

    return application


def _build():
    try:
        from app import create_app
        return create_app()
    except Exception as exc:
        # Anywhere but a serverless host, failing to start should stop
        # the process loudly. On Vercel a crash is an opaque 500 on every
        # page, so say what is wrong instead.
        if not os.environ.get("VERCEL"):
            raise
        traceback.print_exc(file=sys.stderr)
        if isinstance(exc, KeyError):          # a required setting is missing entirely
            problems = [f"{exc.args[0]} is not set."]
        elif type(exc).__name__ == "ConfigError":   # by name: app.config may not have imported
            problems = [line.strip(" -") for line in str(exc).splitlines() if line.strip().startswith("-")] or [str(exc)]
        else:
            problems = [f"Start-up failed with {type(exc).__name__}. See the server log."]
        return _setup_page(problems)


app = _build()
