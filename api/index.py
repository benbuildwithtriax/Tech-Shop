"""Vercel entry point. vercel.json sends every request that is not a
static file to this module, and Vercel's Python runtime serves the WSGI
application it finds in `app`. Everywhere else, use run.py or a WSGI
server pointed at `run:app`."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402

app = create_app()
