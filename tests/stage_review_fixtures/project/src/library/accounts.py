"""Members' accounts."""

from library import db


class HasLoans(Exception):
    pass


def close(member_id):
    """Close a member's account. Refused while they still have books."""
    with db.transaction():
        if db.query("SELECT 1 FROM loans WHERE member_id = ? AND returned_at IS NULL", (member_id,)):
            raise HasLoans
        db.query("UPDATE members SET closed = 1 WHERE id = ?", (member_id,))
