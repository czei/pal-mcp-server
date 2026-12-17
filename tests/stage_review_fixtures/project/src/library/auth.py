"""Who is signed in, and what they may do."""

from library import db


class NotSignedIn(Exception):
    pass


class NotAllowed(Exception):
    pass


def current_member(request):
    """Return the signed-in member's ID."""
    member_id = request.session.get("member_id")
    if member_id is None:
        raise NotSignedIn
    return member_id


def require_staff(request):
    """Return the signed-in member's ID if they have the staff role."""
    member_id = current_member(request)
    rows = db.query("SELECT role FROM members WHERE id = ?", (member_id,))
    if not rows or rows[0]["role"] != "staff":
        raise NotAllowed
    return member_id
