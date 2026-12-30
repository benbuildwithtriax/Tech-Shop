import smtplib
from email.message import EmailMessage

from flask import current_app


class EmailError(Exception):
    """Sending failed (SMTP down, bad credentials, and so on)."""


def send_email(to, subject, body):
    """Sends a plain-text email using the backend named in MAIL_BACKEND.

    One function, three backends, so callers never care HOW mail goes out:
      console: logs the whole message. The development default: test the
               reset flow with no mail server, by copying the link from
               the terminal.
      memory:  appends to app.extensions["email_outbox"], so tests can
               assert on exactly what would have been sent.
      smtp:    real delivery through any SMTP provider (Gmail, Mailgun,
               SES, ...). Required in production by validate_config.
    """
    backend = current_app.config["MAIL_BACKEND"]
    message = {"to": to, "subject": subject, "body": body}

    if backend == "memory":
        current_app.extensions.setdefault("email_outbox", []).append(message)
    elif backend == "console":
        # Includes the body, and therefore any reset link, which is fine
        # in development and exactly why production can't use this backend.
        current_app.logger.info("email_console_backend", extra={"email": message})
    elif backend == "smtp":
        _send_smtp(message)
    else:
        raise EmailError(f"Unknown MAIL_BACKEND {backend!r}.")


def _send_smtp(message):
    config = current_app.config
    email = EmailMessage()
    email["From"] = config["MAIL_FROM"]
    email["To"] = message["to"]
    email["Subject"] = message["subject"]
    email.set_content(message["body"])

    try:
        # timeout: a hung mail server must not hang the web request forever.
        with smtplib.SMTP(config["MAIL_SERVER"], config["MAIL_PORT"], timeout=10) as smtp:
            if config["MAIL_USE_TLS"]:
                smtp.starttls()  # encrypt BEFORE sending credentials
            if config["MAIL_USERNAME"]:
                smtp.login(config["MAIL_USERNAME"], config["MAIL_PASSWORD"])
            smtp.send_message(email)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailError(str(exc)) from exc
