import json
import logging
import os
import sys
from datetime import datetime, timezone

# Fields the stdlib logging.LogRecord already carries — anything else
# on the record came from an `extra={...}` kwarg in a log call, and
# gets folded into the JSON output automatically.
_RESERVED_LOG_RECORD_KEYS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "taskName",
}


class JsonFormatter(logging.Formatter):
    """Renders each log record as one JSON line. Grep-able now, and
    drops straight into a log aggregator (CloudWatch, Datadog, etc.)
    later without touching a single log call at the source."""

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_RECORD_KEYS:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(app):
    """Wires up JSON logging to stdout. Called once from create_app().

    Stdout, not a file — 12-factor pattern. Whatever's hosting this
    (Render, a Docker container, a systemd unit) already captures
    stdout, so you get logs without owning rotation/retention yourself.
    """
    log_level = os.environ.get("LOG_LEVEL", "INFO").upper()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)

    # Let app.logger calls flow up to the root logger's handler instead
    # of having their own separate (unformatted) handler.
    app.logger.handlers.clear()
    app.logger.propagate = True