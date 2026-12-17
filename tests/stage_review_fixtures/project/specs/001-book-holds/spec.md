# Feature Specification: Book Holds

**Feature Branch**: `001-book-holds`
**Created**: 2026-11-02
**Status**: Approved
**Input**: User description: "Members keep asking us to put a book aside when it comes back. Let them place a hold on a book that is out, tell them when it is ready, and keep it for three days."

## Background

The library lends physical books from one branch. Each title has one copy. Members already sign in to see their loans, and staff already have a desk page where they check books out and in. Today staff keep a paper list of who is waiting for what.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Place a Hold (Priority: P1)

A member finds a book that is on loan to someone else and places a hold on it. They see their place in the queue.

**Why this priority**: Nothing else in this feature works without it.

**Independent Test**: Sign in as a member, place a hold on a book that is out, and see the hold listed with its place in the queue.

**Acceptance Scenarios**:

1. **Given** a book on loan to another member, **When** a member places a hold, **Then** the hold is listed on their holds page with its place in the queue
2. **Given** a book that is on the shelf, **When** a member tries to place a hold, **Then** the hold is refused and the member is told that the book is available now
3. **Given** a member with 5 active holds, **When** they try to place another, **Then** it is refused and they are told the limit

---

### User Story 2 - Collect a Book That Came Back (Priority: P1)

When the book is returned, the first member in the queue gets an email and has 3 days to collect it. Staff see that the book is being kept and for whom.

**Why this priority**: This replaces the paper list.

**Independent Test**: Return a book that two members are waiting for. The first is told it is ready, and staff see it kept for them.

**Acceptance Scenarios**:

1. **Given** a book with two holds, **When** staff check it in, **Then** the hold placed first becomes ready, its member is sent an email, and the desk page shows whom the book is kept for
2. **Given** a ready hold, **When** staff check the book out to that member, **Then** the hold is fulfilled and leaves the queue
3. **Given** a ready hold, **When** staff try to check the book out to a different member, **Then** the desk page refuses and shows whom the book is kept for
4. **Given** a ready hold that was not collected within 3 days, **When** the 3 days end, **Then** the hold expires, its member is told, and the next hold in the queue becomes ready

---

### User Story 3 - Cancel a Hold (Priority: P2)

A member who no longer wants a book cancels the hold, and everyone behind them moves up.

**Why this priority**: Without it, books wait on the shelf for people who do not want them.

**Independent Test**: Cancel the first of two holds and see the second move to first place.

**Acceptance Scenarios**:

1. **Given** a waiting hold, **When** its member cancels it, **Then** it leaves the queue and the holds behind it move up one place
2. **Given** a ready hold, **When** its member cancels it, **Then** the next hold in the queue becomes ready, or the book is available if nobody else is waiting

### Edge Cases

- **The member already has the book on loan**: a hold on it is refused, with that reason.
- **The member already has an active hold on the book**: a second one is refused, with that reason.
- **Two members place a hold at the same moment**: both are accepted, in the order the system recorded them.
- **The email cannot be delivered**: the hold is still ready and the 3 days still run. The desk page marks the member as not reached, so that staff can phone them.
- **A member closes their account**: their active holds are cancelled, as if they had cancelled each one.
- **The book is lost or withdrawn**: staff remove it, all its holds are cancelled, and each member is told.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A signed-in member MUST be able to place a hold on a book that is on loan to another member or kept for one
- **FR-002**: A hold MUST be refused, with the reason, when the book is on the shelf with nobody waiting, when the member has it on loan, or when the member already has an active hold on it
- **FR-003**: Holds on a book MUST be served in the order in which they were placed
- **FR-004**: A member MUST NOT have more than 5 active holds at once. An active hold is one that is waiting or ready
- **FR-005**: A member MUST be able to see their own active holds, each with its place in the queue, and for a ready hold the time until which the book is kept
- **FR-006**: A member MUST be able to cancel their own active holds
- **FR-007**: When a book is returned, the first waiting hold MUST become ready, and its member MUST be sent an email within 15 minutes
- **FR-008**: The email MUST say which book is ready and until when it is kept
- **FR-009**: A ready hold MUST be kept for 3 days (72 hours) from the moment it became ready. If the book has not been checked out to the member by then, the hold MUST expire, the member MUST be told by email, and the next waiting hold MUST become ready
- **FR-010**: A book with a ready hold MUST NOT be checked out to anyone but the member it is kept for
- **FR-011**: Staff MUST be able to see the whole queue for a book, with each member's name and the date of the hold
- **FR-012**: A member MUST NOT be able to find out who else is waiting for a book. They see only their own place in the queue
- **FR-013**: A record of a hold MUST be deleted 12 months after the hold was fulfilled, cancelled or expired, and an email about a hold 12 months after it was sent
- **FR-014**: Staff MUST be able to remove a book from lending, which cancels all its active holds and tells each member by email

### Key Entities

- **Hold**: One member's request for one book. It is waiting, ready, fulfilled, cancelled or expired.
- **Queue**: The waiting and ready holds on one book, in the order they were placed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a test with 5 members who have not seen the feature, at least 4 place a hold within 1 minute without help
- **SC-002**: At least 95% of emails about a ready hold are handed to the mail server within 15 minutes of the book's return, measured over a month
- **SC-003**: No book is checked out to the wrong member while it is kept for someone else, in the automated tests and in the first month of use
- **SC-004**: Staff stop using the paper list within 1 month of release

## Assumptions

- Every member has an email address. The system already requires one.
- Days are counted as 72 hours, including days on which the library is closed. Staff accepted this for the first version.
- Email is the only way members are told. Text messages are not part of this feature.

## Out of Scope

- Holds on books that are on the shelf
- Several copies of one title, or more than one branch
- Fees for books that were not collected
