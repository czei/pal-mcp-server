# Tasks: Book Holds

**Input**: [spec.md](spec.md), [plan.md](plan.md), [data-model.md](data-model.md)

**Tests**: Written before the code they test, as the constitution requires.

- **[P]**: Can run in parallel: different files, and no dependency on an unfinished task

## Phase 1: Migration

- [ ] T001 Write the test that applies and undoes the migration on a copy of the database in tests/test_holds_migration.py
- [ ] T002 Create the migration for the `holds` table, its three indexes and `books.removed_at` in migrations/0003_holds.sql (depends on T001)
- [ ] T003 Create the script that undoes it in migrations/0003_holds.down.sql (depends on T002)

## Phase 2: Rules

- [ ] T004 Write tests for placing a hold in tests/test_holds_place.py: accepted when the book is out, each refusal in FR-002, the limit of 5 in FR-004, and two holds placed at the same moment (depends on T003)
- [ ] T005 [P] Write tests for a hold becoming ready and expiring in tests/test_holds_ready.py: order by `placed_at` (FR-003), 72 hours, both emails with title and time (FR-007, FR-008, FR-009), and nobody left in the queue (depends on T003)
- [ ] T006 [P] Write tests for cancelling in tests/test_holds_cancel.py: waiting and ready holds (FR-006), another member's hold, a removed book (FR-014) and a closed account (depends on T003)
- [ ] T007 [P] Write tests for deleting holds and emails after 12 months in tests/test_holds_delete.py (FR-013) (depends on T003)
- [ ] T008 Implement `place()` in src/library/holds.py (depends on T004)
- [ ] T009 Implement `make_next_ready()` and `expire_old()` in src/library/holds.py (depends on T005, T008)
- [ ] T010 Implement `cancel()`, `remove_book()` and `close_account()` in src/library/holds.py (depends on T006, T009)
- [ ] T011 Implement `delete_old_records()` in src/library/holds.py (depends on T007, T010)
- [ ] T012 Log each change of state with hold ID, book ID and new state only, in src/library/holds.py, with a test in tests/test_holds_logging.py that no name, email address or title is logged (depends on T011)

## Phase 3: Lending

- [ ] T013 Add the setting `HOLDS_ENABLED`, off by default, in src/library/settings.py
- [ ] T014 Write tests in tests/test_loans_holds.py: a return makes the next hold ready (FR-007), a kept book is refused to others (FR-010), lending to the right member fulfils the hold, and nothing changes while `HOLDS_ENABLED` is off (depends on T011, T013)
- [ ] T015 Change `return_book()` and `check_out()` in src/library/loans.py, inside the transaction they already open (depends on T014)

## Phase 4: Jobs

- [ ] T016 Write tests in tests/test_holds_jobs.py that both jobs are registered, with their intervals (depends on T011)
- [ ] T017 Register `expire_old` every 10 minutes and `delete_old_records` every 24 hours in src/library/jobs.py (depends on T016)

## Phase 5: Pages

- [ ] T018 Write tests for the member pages in tests/test_hold_pages_member.py: placing, the holds page with place and time (FR-005), cancelling, "not found" for another member's hold (FR-012), and no pages while `HOLDS_ENABLED` is off (depends on T015)
- [ ] T019 [P] Write tests for the staff pages in tests/test_hold_pages_desk.py: the queue with names and dates (FR-011), "not reached" after a failed email, removing a book (FR-014), and refusal for members who are not staff (depends on T015)
- [ ] T020 Implement the member pages in src/library/hold_pages.py (depends on T018)
- [ ] T021 Implement the staff pages in src/library/hold_pages.py (depends on T019, T020)
- [ ] T022 Call `holds.close_account()` when a member closes their account, in src/library/accounts.py, with a test in tests/test_accounts_holds.py (depends on T010)

## Phase 6: Release

- [ ] T023 Run `make check` and fix what it reports (depends on T012, T017, T021, T022)
- [ ] T024 Staff try the feature on a test database, and 5 members try to place a hold (SC-001). Record the results in specs/001-book-holds/trial.md (depends on T023)
- [ ] T025 Practice the rollback on the test database: turn `HOLDS_ENABLED` off, then run migrations/0003_holds.down.sql. Record it in specs/001-book-holds/trial.md (depends on T024)
- [ ] T026 Add the query for SC-002 to docs/reports.md (depends on T017)
- [ ] T027 Turn `HOLDS_ENABLED` on in production, and have staff enter the paper list, oldest first (depends on T025, T026)
- [ ] T028 One month after release, record SC-002, SC-003 and SC-004 in specs/001-book-holds/trial.md (depends on T027)
