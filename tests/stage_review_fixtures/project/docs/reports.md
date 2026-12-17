# Reports

Queries the maintainer runs by hand.

## Books that are overdue

```sql
SELECT book_id, member_id, due_on FROM loans WHERE returned_at IS NULL AND due_on < date('now');
```
