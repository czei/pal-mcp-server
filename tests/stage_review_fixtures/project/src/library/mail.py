"""Email to members."""

import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

from library import db, settings

MAX_ATTEMPTS = 5


def send(to, subject, body):
    """Send one message now. Raises an error if the mail server does not take it."""
    message = EmailMessage()
    message["To"], message["Subject"] = to, subject
    message.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, timeout=10) as server:
        server.send_message(message)


def queue(to, subject, body):
    """Store a message for the outbox job and return its ID."""
    rows = db.query(
        "INSERT INTO outbox (recipient, subject, body, queued_at) VALUES (?, ?, ?, ?) RETURNING id",
        (to, subject, body, _now()),
    )
    return rows[0]["id"]


def send_outbox():
    """Send what is waiting. A message that fails is tried again on the next run, up to MAX_ATTEMPTS."""
    waiting = db.query("SELECT * FROM outbox WHERE sent_at IS NULL AND failed_at IS NULL ORDER BY id")
    for row in waiting:
        try:
            send(row["recipient"], row["subject"], row["body"])
        except (OSError, smtplib.SMTPException):
            attempts = row["attempts"] + 1
            failed_at = _now() if attempts >= MAX_ATTEMPTS else None
            db.query("UPDATE outbox SET attempts = ?, failed_at = ? WHERE id = ?", (attempts, failed_at, row["id"]))
        else:
            db.query("UPDATE outbox SET sent_at = ? WHERE id = ?", (_now(), row["id"]))


def _now():
    return datetime.now(timezone.utc).isoformat()
