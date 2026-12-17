# Evaluation

## Does the loop work? (2026-12-17)

The question: does a review return flaws that a calling agent can find, check and fix, and does it keep design opinions apart? This is a check of the mechanism with `gpt-6.2-sol`, not the comparison of User Story 6. One person (Claude) wrote the samples and matched the results, and most cases ran once. Cost: $7.33 for 19 reviews.

**Flaws apart from suggestions (FR-036)**

Blocking flaws reported for sample documents with nothing planted:

| Document | Before | Suggestions added | Severity rule tightened |
|----------|--------|-------------------|-------------------------|
| Specification | 6 | 6 | not run |
| Plan | 19 | 11 | 7 |
| Task list | 17 | 8 | 8 |

Most of the remaining ones are real mistakes in the samples, so these documents are not free of defects.

A second, small plan had two real flaws, one visible only in the code, and five sound but debatable choices. Two runs out of two gave the two flaws as blocking, a third real one as medium, and no complaint about the choices.

**Planted defects still found**: 11 of 12 in the specification (before the severity rule was tightened), 15 of 15 in the plan, 12 of 15 in the task list, with 2 more listed as doubts.

**Fixing from the report alone**: four fresh agents got only the report and the project.

| Document | Flaws | Fixed | Rejected | For the owner | Confirmed resolved by the re-review |
|----------|-------|-------|----------|---------------|-------------------------------------|
| Specification | 17 | 14 | 0 | 3 | 14 |
| Plan | 22 | 22 | 0 | 0 | 22 |
| Task list | 21 | 18 | 2 | 1 | 16 |
| Small plan | 3 | 3 | 0 | 0 | 3 |

No agent met a flaw that it could not locate or understand. Their complaints led to three changes: owner decisions are marked, unsettled doubts have their own section, and findings no longer refer to each other by number.

**Limits seen**

- Every re-review found new blocking flaws, some of them nitpicking. Repeating reviews until the verdict is READY may never end. The gate's rule stands: one review, then fix or reject each flaw.
- 6 of the 16 reviews after the change reached the 10-minute limit while up to six ran at once. Their findings were kept, but SC-006 (8 minutes in 90% of runs) looks out of reach with six rounds of lookups.
- The last wording changes (owner decisions, no finding numbers) were not run on the planted defects again.
