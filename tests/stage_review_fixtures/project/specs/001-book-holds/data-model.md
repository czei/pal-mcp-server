# Data Model: Book Holds

## Table `holds` (new)

| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER | Primary key, increasing |
| `book_id` | INTEGER | References `books.id` |
| `member_id` | INTEGER | References `members.id` |
| `state` | TEXT | `waiting`, `ready`, `fulfilled`, `cancelled` or `expired` |
| `placed_at` | TEXT | UTC |
| `kept_until` | TEXT | UTC. Set when the hold becomes ready, otherwise null |
| `ended_at` | TEXT | UTC. Set when the hold is fulfilled, cancelled or expired |
| `outbox_id` | INTEGER | The latest email about this hold, so that the desk page can show whether it was sent |

**Indexes**

- Unique on `book_id, member_id` where `state` is `waiting` or `ready`: one active hold per member and book
- Unique on `book_id` where `state` is `ready`: one ready hold per book
- On `state, kept_until`, for the expiry job

The place in the queue is not a column. It is counted from `placed_at` and `id`.

## States

```text
waiting → ready → fulfilled
   │        ├───→ expired
   └────────┴───→ cancelled
```

## Existing tables used

- `books`: gains `removed_at` (TEXT, UTC, null), set when staff remove a book from lending
- `members`, `loans`, `outbox`: unchanged
