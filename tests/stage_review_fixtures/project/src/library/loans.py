"""Lending books and taking them back."""

from datetime import datetime, timedelta, timezone

from library import db, settings


class NotAvailable(Exception):
    pass


def check_out(book_id, member_id):
    """Lend a book to a member."""
    with db.transaction():
        if db.query("SELECT 1 FROM loans WHERE book_id = ? AND returned_at IS NULL", (book_id,)):
            raise NotAvailable
        due_on = datetime.now(timezone.utc) + timedelta(days=settings.LOAN_DAYS)
        db.query(
            "INSERT INTO loans (book_id, member_id, due_on) VALUES (?, ?, ?)",
            (book_id, member_id, due_on.date().isoformat()),
        )


def return_book(book_id):
    """Record that a book came back."""
    with db.transaction():
        db.query(
            "UPDATE loans SET returned_at = ? WHERE book_id = ? AND returned_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), book_id),
        )
