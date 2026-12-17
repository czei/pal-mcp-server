---
name: speckit-pal-review
description: Review the document or code a spec-kit command just produced (spec, plan, tasks or implementation) with one outside model through PAL, then fix the clear flaws and ask about true judgement calls. Invoked automatically by spec-kit after_* hooks.
argument-hint: "(invoked as a spec-kit after_* hook — no manual arguments needed)"
user-invocable: true
disable-model-invocation: false
---

# PAL Review Gate

A spec-kit hook invoked you to have the preceding command's output reviewed by an outside
model. PAL (`mcp__pal__codereview`) is the required reviewer here.

This is a **review-and-fix gate**: run the review, fix the clear flaws yourself, and involve
the user only for a true judgement call. Everything you change appears in the report.

## Step 1 — Stage and feature directory

| Event             | Under review                                | `review_target` |
|-------------------|---------------------------------------------|-----------------|
| `after_specify`   | `spec.md`                                   | `spec`  |
| `after_plan`      | `plan.md`                                   | `plan`  |
| `after_tasks`     | `tasks.md`                                  | `tasks` |
| `after_implement` | the implementation diff                     | see "Reviewing an implementation" |

The event is named in your invocation. If it is not, take the most recently modified of the
three documents, or `after_implement` if there is also a large code diff.

Get `FEATURE_DIR` from `.specify/scripts/bash/check-prerequisites.sh --json --paths-only`, run
from the repo root. Keep `--paths-only`: without it the script fails until a plan exists. If it
fails anyway, use the `specs/` directory matching the current git branch.

## Step 2 — Review the document

Call `mcp__pal__codereview` once:

- `review_target` from the table, and `primary_document`: the document's absolute path
- `relevant_files`: the absolute path of every one of these that exists, as files, not folders
  - spec: `.specify/memory/constitution.md`, and `feature-request.md` in `FEATURE_DIR`
  - plan: `spec.md`, the constitution, `research.md`, `data-model.md`, `quickstart.md`, each file in `contracts/`
  - tasks: `spec.md`, `plan.md`, the constitution, `research.md`, `data-model.md`, `quickstart.md`, each file in `contracts/`
- `model`: `"auto"`, which picks a strong reviewer from another company
- `step`: `"Review the <stage>"`, `step_number`: 1, `total_steps`: 1, `next_step_required`: false, `findings`: `"n/a"`

The reviewer opens other project files itself when it needs them.

**If `codereview` has no `review_target` parameter**, the running PAL server predates document
reviews and would treat the document as code. Skip the call. The outcome is NOT REVIEWED; tell
the user to update PAL and restart Claude Code.

**The review takes 2 to 10 minutes**, so Claude Code may move it to the background. Wait for its
result, and leave the document and its reference files as they are until it arrives. The step is
done when you have read a report that starts with a verdict. If the call fails, or never returns
one, the outcome is NOT REVIEWED.

## Step 3 — Read the outcome

Compare `shasum -a 256` of the document and each reference with the hashes in the report's
**Review record**. Reference names there are relative to the project.

| Outcome | What to do |
|---------|------------|
| **NOT REVIEWED** | Stop: give the reason, and let the user decide whether to continue |
| Any verdict marked **not independent** | Triage the flaws, then stop as for NOT REVIEWED |
| A hash differs | The current version has not been reviewed. Triage the flaws, say which file changed, then stop as for NOT REVIEWED |
| **NEEDS REVISION** | Triage. Go on once every critical and high flaw is fixed or rejected |
| **READY** | Triage any lesser flaws. Go on |

Only the last two let the next stage start, and only READY may be called a pass.

## Step 4 — Triage

Check each flaw against the documents and the code before acting on it: reviewers are sometimes
wrong. Do the same with each entry under **Doubts to check**; one that turns out to be real is a
flaw like any other. Then put every flaw, of any severity, in one of three groups.

**Fix now.** It is real, there is one sensible remedy, and the remedy stays inside what the spec,
plan and constitution already say: contradictions between documents, a requirement with no task,
wrong order, false claims about the code, gaps whose answer is already written down elsewhere.
Take critical and high first. When a fix changes something other files repeat, change it there too.

**Reject.** It is wrong, does not apply to this project, or is out of scope. Keep the reason, in
one line.

**Judgement call.** The user decides when:

- the remedy begins with "Owner decision:", unless the documents already settle it
- the fix would change what the product does, its scope, or a requirement or success criterion
- several reasonable remedies differ in ways that matter, and nothing written chooses between them
- the fix would add or swap a dependency, change the architecture, or amend the constitution
- the fix would weaken a safety rule, or is destructive or hard to reverse
- only the user can tell whether the flaw is real
- the fix is large enough to displace the work the user asked for

Between "fix now" and "judgement call", fix it if the change is small and easily reverted, and
say so. Apply every fix before asking, then ask all the open questions together in plain text,
each with your recommendation.

**Suggestions** are not flaws. Leave them alone, unless one is plainly worth a small edit. They
need no reason and no question.

One review per stage. Another review always finds something new, so run one only if the user asks,
passing the earlier flaws as `prior_findings`. Commit only if the user has asked for that.

## Step 5 — Save the record

Write `FEATURE_DIR/reviews/<date>-<stage>.md`, adding `-2`, `-3` and so on if it exists:

- the verdict and the reviewer
- one line per flaw: its ID, severity, the problem, and fixed, rejected (why) or waiting for the user
- the **Review record** JSON block, copied unchanged

With no Review record in the report, skip this step.

## Step 6 — Report

Lead with the outcome, and the checks that limit it: anything under **Checks not performed**, and
a review that **stopped early**. Then:

- **FIXED** — one line each on what changed
- **REJECTED** — each with its reason
- **NEEDS YOUR DECISION** — each with its options and your recommendation

Every flaw in the review appears under exactly one of these; leave out an empty heading. Mention
suggestions only by number, or name the ones you took. If you changed the document, say that the
fixed version has not been reviewed again.

End with one line: proceed to the next stage, or waiting on the decisions above.

## Reviewing an implementation

For `after_implement`, call `mcp__pal__codereview` with `review_target: "code"`, leaving it out
if the parameter does not exist, on the files changed (`git diff` and `git diff --staged`).

- One model, no `debate_mode`, from a different company than the one that wrote the code. Use
  several models only when the user asks.
- `review_type: "quick"` normally. When a user story or the whole feature is finished, use
  `"full"`, over everything since the last full review.
- Focus: correctness, regressions, security, serialization safety, and integration wiring (does
  every new call actually connect).

The reviewer can open other files here too, so wait for the result as in Step 2. If it holds
`review_before_lookups`, also triage any finding there that the final review neither repeats nor
withdraws with a reason. Check what is listed under `open_checks` like a doubt.

Triage as in Step 4. There, "fix now" also covers bugs, missing bounds or error handling, races,
hangs, resource leaks, security holes and missing tests. Add or update a test for each fix, and
re-run the project's full checks (tests, linter, formatter) until they pass. Then report as in
Step 6, with the check results.
