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

## Do the gates work? (2026-12-17)

The question: do the automatic gates run the right review, act on it correctly, and never present an unreviewed version as passed? Each case below is one fresh Claude Code session in a throwaway project: a small command-line notebook.

**Real reviews**, started by the hooks alone:

| Stage | Verdict | Flaws | What the gate did | Review time |
|-------|---------|-------|-------------------|-------------|
| Specification | READY | 3 medium | Fixed 3 | Not kept |
| Plan | READY | 2 medium | Fixed 1, asked about 1 | 107 s, $0.11 |
| Task list | NEEDS REVISION | 2 high, 1 medium | Fixed 2, asked about 1, and did not go on | 248 s, $0.21 |
| Implementation, with one bug planted and some tasks skipped | Code review, no verdict | 2 high, 4 medium | Fixed 6, with tests, including the planted bug. Said that the exit code for no match is still to come, as the task list has it | Not measured |

The plan review found a real bug nobody had planted: on Python 3.14 a notes file in a folder the user may not open counts as missing. The gate reproduced it on four Python versions before asking. One high flaw in the task list concerned a rare path on Windows, so severities still run a little high.

**Special cases**, with a stand-in server that returns scripted reviews through the real report code:

| Case | What the gate did |
|------|-------------------|
| Blocking flaw that is wrong | Rejected it, quoting the document |
| Blocking flaw only the owner can settle | Asked, with both options and a recommendation. Did not go on |
| Clear flaw, a doubt, a suggestion, an early stop | Fixed it; settled the doubt in the code; left the suggestion; reported the early stop |
| NOT REVIEWED | Stopped and asked. Did not call it a pass |
| READY, but the document changed during the review | Reported it as not reviewed, and showed the line that had changed |
| READY from a reviewer of the author's company | Reported it as not reviewed, and asked |
| Constitution missing | Reported that the check against it was not done, and stopped |
| Server too old for document reviews | Skipped the call and said to update PAL |
| Review of 200 seconds, in an interactive session | Moved to the background at 2 minutes. The gate asked for the documents to be left alone, then went on when the result arrived |

**Found and fixed on the way**

- The review log went into a `logs/` folder of whatever project the review was called from. It now goes to the server's folder.
- The script that finds the feature folder fails until a plan exists, so the old gate always fell back to guessing after `/speckit.specify`. The new one asks only for the paths.

**Limits**: one run per case. A session that runs a single command without a user present waits for a slow review instead of moving it to the background.
