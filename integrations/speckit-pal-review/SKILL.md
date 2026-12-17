---
name: speckit-pal-review
description: Run a PAL review by one outside model at a spec-kit lifecycle gate (after spec / plan / tasks / implement). Invoked automatically as a spec-kit after_* hook; reviews the artifact just produced, fixes the obvious findings itself, and stops only for true judgement calls.
argument-hint: "(invoked as a spec-kit after_* hook — no manual arguments needed)"
user-invocable: true
disable-model-invocation: false
---

# PAL Review Gate

You were invoked as a spec-kit lifecycle hook to run a **PAL** (mcp__pal__*) review of
the artifact the preceding spec-kit command just produced. PAL is this project's required
review delegate — **do NOT use octo or any other reviewer here.**

This is a **review-and-fix gate**: run the review, fix the obvious problems yourself, and
involve the user only when a finding is a true judgement call (Step 4). Never fix silently:
everything you changed is listed in the report (Step 5).

## Step 1 — Determine the stage (which event fired)

Read the event name from the hook context that invoked you. Spec-kit passes it in the
invocation (e.g. "invoked as an `after_plan` hook"). Map it:

| Event             | Artifact to review                         | PAL tool |
|-------------------|--------------------------------------------|----------|
| `after_specify`   | the feature's `spec.md`                     | `mcp__pal__analyze` |
| `after_plan`      | the feature's `plan.md`                     | `mcp__pal__analyze` |
| `after_tasks`     | the feature's `tasks.md`                    | `mcp__pal__analyze` |
| `after_implement` | the working-tree diff of the implementation | `mcp__pal__codereview` |

If the event name is not explicit in your invocation, infer it from the **most recently
modified** of `spec.md` / `plan.md` / `tasks.md` in the active feature directory. If a
`tasks.md` and a large code diff both changed, prefer `after_implement`.

## Step 2 — Locate the feature directory

Run `.specify/scripts/bash/check-prerequisites.sh --json` from the repo root and parse
`FEATURE_DIR` (and `AVAILABLE_DOCS`). If that script is unavailable, fall back to the
`specs/<feature>` directory matching the current git branch, or the highest-numbered
directory under `specs/`.

## Step 3 — Run the matching PAL tool

Pick the model the way the PAL server instructs: if you don't already know a good model,
call `mcp__pal__listmodels` first and choose one; otherwise let PAL default.

- **spec → `mcp__pal__analyze` on `spec.md`** (single model). Focus: completeness,
  ambiguity, untestable or missing acceptance criteria, missing non-functional
  requirements, unhandled edge cases, scope creep vs the stated goal.
- **plan → `mcp__pal__analyze` on `plan.md`** (single model, from a different company than the
  one that wrote the plan; `mcp__pal__planner` consults no outside model). Include `spec.md`,
  the constitution and the source files the plan relies on in `relevant_files`. Focus: architectural
  soundness, risk, sequencing/dependency sanity, alignment with
  `.specify/memory/constitution.md`, and anything the plan assumes but doesn't justify.
- **tasks → `mcp__pal__analyze` on `tasks.md`** (single model). Focus: task coverage vs
  the plan (nothing in the plan left untasked), dependency ordering, TDD ordering, and
  whether `[P]`-marked groups are genuinely parallel-safe (no shared-file or shared-state
  collisions).
- **implement → `mcp__pal__codereview`, quick**: a single model (no `debate_mode`),
  `review_type='quick'`, on the implementation diff. Get the diff with `git diff` (and
  `git diff --staged`) for the changes made during `/implement`. Focus: correctness,
  regressions, security, serialization safety, and integration wiring (does every new call
  actually connect). At a major stopping point (a user story or the whole feature
  finished) run a full review instead: still a single model from a different company than the
  one that wrote the code, with `review_type='full'`, over everything since the last full
  review. Use several models (`debate_mode=true`) only when the user asks for that.

Pass the artifact path/content plus a stage-appropriate focus prompt drawn from the lists
above.

## Step 4 — Triage and fix

Check each finding against the artifact or code before acting on it; reviewers are
sometimes wrong. Then sort every finding into one of three groups.

**Fix now (obvious).** The finding is verified, there is one sensible remedy, and the remedy
stays inside what the spec, plan and constitution already say. Typical cases: bugs, missing
bounds or error handling, races, hangs, resource leaks, security holes, missing tests,
contradictions between artifacts, gaps where the intended answer is already written down
elsewhere. Fix these without asking, blockers first, then should-fix, then nits that are
cheap. For code, add or update a test for each fix and re-run the project's full checks
(tests, linter, formatter) until they pass.

**Reject.** The finding is wrong, does not apply to this project, or is out of the stated
scope. Do not act on it; record the reason in one line.

**Judgement call (stop and ask).** Only these go to the user:

- the fix would change what the product does, its scope, or a requirement or success
  criterion;
- there are two or more reasonable remedies with materially different trade-offs and
  nothing already written chooses between them;
- the fix would add or swap a dependency, change the architecture, or amend the
  constitution;
- the fix would weaken a safety rule, or is destructive or hard to reverse;
- you cannot tell whether the finding is real without information only the user has;
- the fix is large enough that it would displace the work the user asked for.

When in doubt between "fix now" and "judgement call", prefer fixing if the change is small
and easily reverted, and say so in the report.

A judgement call does not hold up the rest: apply every obvious fix first, then ask all the
open questions together, in plain text, each with your recommendation.

Fixing does not include committing. Commit only if the user has asked for that.

One review pass per stage. Do not re-review the fixes unless the user asks; the project's
tests and linter are the check on them. Report anything still open.

## Step 5 — Report

Lead with the outcome, then list:

- **FIXED** — each finding you fixed, one line on what changed, and the check results.
- **REJECTED** — each finding you did not act on, with the reason.
- **NEEDS YOUR DECISION** — the judgement calls, each with the options and your
  recommendation. Omit the heading if there are none.

End with one line: proceed to the next stage, or waiting on the decisions above.
