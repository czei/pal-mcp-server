# Implementation Plan: Book Holds

**Branch**: `001-book-holds` | **Date**: 2026-11-04 | **Spec**: [spec.md](spec.md)

## Summary

Members place holds on books that are out. A returned book is kept for the first member in the queue for 72 hours, then passes to the next. Everything runs in the existing process and database, with one new table, one new module for the rules and one for the pages.

## Technical Context

**Language/Version**: Python 3.12
**Dependencies**: None new
**Storage**: The existing SQLite database, with a new `holds` table ([data-model.md](data-model.md))
**Testing**: pytest, written before the code
**Scale**: About 2,000 members and 100 active holds

## Constitution Check

| Principle | How this plan meets it |
|-----------|------------------------|
| I. Safe Queries | All queries go through `db.query()`, with values passed as parameters |
| II. Tests First | Each step below starts with its tests |
| III. Reader Privacy | Queue pages are for staff only. Members see only their own place. Records are deleted after 12 months. Logs hold IDs only |
| IV. Reversible Changes | The migration comes with a script that undoes it, and both are tested |
| V. Few Moving Parts | No new service or library |
| VI. Time | All times are stored in UTC |

## Design

### Rules (`src/library/holds.py`, new)

- `place(book_id, member_id)` checks the refusal reasons in FR-002 and the limit of 5 (FR-004), then adds the hold.
- `cancel(hold_id, member_id)` cancels a member's own active hold (FR-006). If the hold was ready, it calls `make_next_ready()`.
- `make_next_ready(book_id)` marks the oldest waiting hold as ready, sets `kept_until` to 72 hours from now (FR-007, FR-009) and queues the email (FR-008).
- `expire_old()` expires ready holds whose `kept_until` has passed, queues an email to each member and calls `make_next_ready()` for each book (FR-009).
- `remove_book(book_id)` cancels all active holds of a book and queues an email to each member (FR-014).
- `close_account(member_id)` cancels a member's active holds through `cancel()`.
- `delete_old_records()` deletes holds that ended more than 12 months ago, and messages in the `outbox` table that were queued more than 12 months ago (FR-013).

Each of these functions does all its reading and writing inside one `db.transaction()`. That function takes SQLite's write lock at the start, so two requests cannot both act on the same state. This settles two members placing a hold at the same moment, and a cancellation that crosses with an expiry.

### Order in the queue

The place in the queue is not stored. It is counted from `placed_at` and `id` when a page is shown (FR-003, FR-005), so nothing has to be renumbered when a hold is cancelled.

### Returning and lending

- `loans.return_book()` calls `holds.make_next_ready()` after it records the return (FR-007).
- `loans.check_out()` refuses when the book has a ready hold for another member (FR-010), and marks the hold fulfilled when it is for the same member.

Both changes are made inside the transaction that those functions already open.

### Email

Emails are sent with the existing `mail.queue()`, which stores the message in the `outbox` table. The existing job sends what is in the outbox every minute and tries again when sending fails, so a short failure of the mail server does not lose a message. After the last failed attempt the message is marked as failed. The desk page shows "not reached" for a ready hold whose message failed.

### Background jobs

Two jobs are registered with the existing `run_every()`:

- `holds.expire_old`, every 10 minutes
- `holds.delete_old_records`, every 24 hours

`run_every()` keeps its schedule in memory and runs each job once at startup. Both jobs find their work in the database, so a restart loses nothing.

### Pages (`src/library/hold_pages.py`, new)

| Page | Who | What |
|------|-----|------|
| `POST /books/<id>/holds` | Signed-in member | Place a hold (FR-001, FR-002, FR-004) |
| `GET /holds` | Signed-in member | Own active holds with place and time (FR-005) |
| `POST /holds/<id>/cancel` | The hold's member | Cancel (FR-006) |
| `GET /desk/books/<id>/queue` | Staff | Whole queue with names and dates (FR-011) |
| `POST /desk/books/<id>/remove` | Staff | Remove the book from lending (FR-014) |

- Member pages call the existing `auth.current_member()`. The cancel page also compares the hold's `member_id` with the signed-in member, and answers "not found" if they differ, so that it does not reveal that the hold exists (FR-012).
- Staff pages call the existing `auth.require_staff()`, which raises an error unless the signed-in member has the staff role.

### Logging

Each change of a hold's state is logged with the hold ID, book ID and new state. Names, email addresses and titles are never logged.

## Steps

Each step starts with its tests, and can be merged on its own.

1. **Migration**: the `holds` table, with its undo script. Test both on a copy of the database.
2. **Rules**: `holds.py`, not yet called from anywhere.
3. **Lending**: the changes to `return_book()` and `check_out()`. With no holds in the table, they behave as before.
4. **Jobs**: expiry and deletion.
5. **Pages**: behind the setting `HOLDS_ENABLED`, which is off.
6. **Trial**: staff try it on a test database. SC-001 is measured here with 5 members.
7. **Release**: turn `HOLDS_ENABLED` on. Staff enter the paper list, oldest first.

**Rollback**: Turn `HOLDS_ENABLED` off, which hides the pages and stops `return_book()` and `check_out()` from looking at holds. The table stays. If the feature is dropped for good, run the undo script.

## Measuring

- SC-002 is measured from the `outbox` table, which records when a message was queued and when it was sent.
- SC-003 is covered by the tests of step 3, and staff report any case in the first month.
- SC-004: the maintainer asks the staff one month after release.
