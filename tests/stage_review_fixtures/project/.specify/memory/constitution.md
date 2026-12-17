# Library Constitution

## Principles

### I. Safe Queries

Every database query MUST use bound parameters. SQL text MUST NOT be built from values.

### II. Tests First

Every change MUST come with automated tests, and the tests for new behavior MUST be written before the code.

### III. Reader Privacy

- What a member borrows or asks for is private. It MUST be visible only to that member and to staff
- Records that link a member to a book MUST have a stated retention period of at most 12 months
- Logs MUST NOT contain names, email addresses or book titles

### IV. Reversible Changes

Every database migration MUST have a script that undoes it, and both MUST be tested.

### V. Few Moving Parts

The application runs as one process with one SQLite database. A new service or runtime library MUST be approved by the maintainer and named in the plan.

### VI. Time

Times MUST be stored in UTC. They are shown in the library's time zone.

## Quality Gate

`make check` runs the linter and all tests. It MUST pass before a change is merged.

**Version**: 1.2.0
