# Contract: `codereview` with a document target

When the target resolves to `code`, nothing changes except that a single outside reviewer can also look up files.

## New parameters

| Parameter | Type | Default | Meaning |
|-----------|------|---------|---------|
| `review_target` | `code`, `spec`, `plan`, `tasks` | inferred | What is under review |
| `primary_document` | absolute path | inferred | The one document under review |
| `second_opinion` | boolean | false | Add an independent reviewer from a third company |
| `prior_findings` | array of `{id, problem}`, with optional `severity` and `location` | none | Earlier findings to re-check |
| `allow_lookups` | boolean | true | Let the reviewer open project files that were not listed |
| `author_family` | string | `anthropic` | Company whose model wrote the document |

## Existing parameters for document targets

| Parameter | Use |
|-----------|-----|
| `relevant_files` | The document and its reference material, as individual files: folders are refused, not expanded. May be left out if `primary_document` is given, which needs a change to the current step 1 check. To supply the original feature request as a file, name it `feature-request.md` or `request.md` |
| `review_validation_type: internal`, `use_assistant_model: false` | No outside review is wanted: returns `NOT REVIEWED` and sends nothing |
| `focus_on` | Extra focus note |
| `model` | `auto`, or no model, uses the configured reviewer. When `DEFAULT_MODEL` is `auto`, the schema requires a model, so send `auto`; a named model is used as given |
| `severity_filter` | Filters the displayed list, never the verdict |
| `step`, `findings` | Required by the schema; not shown to the reviewer |
| `step_number`, `total_steps`, `next_step_required` | Ignored: a document review runs on the first call |
| `debate_*`, `synthesis_*` | Ignored; the report says so if they were sent |

## Choosing the target

0. A `continuation_id` from a code review: stays a code review
1. Explicit `review_target`
2. `primary_document` named `spec.md`, `plan.md` or `tasks.md`
3. Exactly one file in `relevant_files`, with one of those names
4. Only Spec Kit documents supplied, more than one, no primary: returns a question
5. Otherwise `code`. This includes a plan sent with source files and no target, so callers are told to always name the target

With an explicit document target and no `primary_document`, the one supplied file with that stage's standard name is used; otherwise a question is returned. A `primary_document` with another name and no `review_target` also returns a question.

To force a code review of a lone `spec.md`, send `review_target: "code"`.

## Choosing the reviewer

1. A model the user named. If it is from the author's family, or its family is unknown, the report says the review is not independent. It has no fallback, because the user chose which company sees the document
2. Otherwise the first available model in `STAGE_REVIEW_MODELS` known to be from another family

A second opinion uses the next available model known to be from a third family. If there is none, the report says so and the single review stands. Both reviewers start from the same files, chosen to fit the smaller of their context windows, and each follows its own hunches. A reviewer may fall back only to a family that neither the author nor the other reviewer uses. Otherwise it fails and the other review stands.

## Following hunches

The reviewer's first answer is a complete review. It may also ask for lookups; the server runs them, sends back the results, and the reviewer answers again. This repeats until it asks for nothing more or reaches a limit. The message format is in [reviewer-messages.md](reviewer-messages.md).

**What can be opened**: text files that git tracks, or would track, in the project holding the document under review.

**What is refused**, even if tracked:

- Files git ignores, and anything outside the project after links are resolved
- Files with names used for secrets: `.env` and variants (not examples such as `.env.example`), key and certificate files, credential files such as `.netrc`, and folders such as `.ssh` and `.aws`
- Files containing a private key or a recognizable API key

The last two rules also apply to files the caller lists for a document review.

| Limit | Default | When reached |
|-------|---------|--------------|
| Rounds of lookups | 6 | Reviewer is told to finish |
| Lookups per round | 6 | The rest are not run, and it is told so |
| Text returned, whole review | 60,000 tokens, or less if the context window is smaller | Reviewer is told to finish |
| Time, whole review | 10 minutes | Latest findings are reported |

Lookups are off when `allow_lookups` is false or the project is not under git, or the project is the whole home folder.

## Failures

The first answer:

| First request | Second request | Result |
|---------------|----------------|--------|
| Usable | None | Reviewed |
| Malformed | Repair, same model | Reviewed if usable, otherwise this reviewer failed |
| Provider error | Next configured model, if at least 90 seconds remain and no model was named | Reviewed by the fallback, otherwise failed |
| Timed out | None | This reviewer failed |
| Longer than the model can take, so not sent | As for a provider error | As for a provider error |

Later answers: after a malformed answer, a provider error or a timeout, the review ends with the findings from the last good answer. The report says it stopped early and names the checks left open. Nothing is retried, and no other model takes over partway.

A model with no API key is skipped without counting as a request. With a second opinion, one reviewer's failure never discards the other's review. A fallback sends the same files to another provider.

## Example

```json
{
  "step": "Review the task list",
  "step_number": 1,
  "total_steps": 1,
  "next_step_required": false,
  "findings": "n/a",
  "model": "auto",
  "review_target": "tasks",
  "primary_document": "/repo/specs/002-x/tasks.md",
  "relevant_files": ["/repo/specs/002-x/plan.md", "/repo/specs/002-x/spec.md"]
}
```

## Response

Markdown, in this order. Empty sections are left out.

1. **Verdict**: `READY`, `NEEDS REVISION` or `NOT REVIEWED`, the reviewer's name, any independence note, and the blocking findings in one sentence each
2. **Findings** by severity: location, focus area, problem, remedy. With a second opinion, one list per reviewer
3. **Withdrawn findings**, with reasons
4. **Coverage gaps** by requirement ID or heading (plan and tasks)
5. **Checks not performed**, and material not seen
6. **Files the reviewer opened**, with why, and any it was refused
7. **Earlier findings**: resolved, not resolved, unclear
8. **Review record**: a JSON block for the caller to save

A review with no findings says so and lists the focus areas checked.

```json
{
  "stage": "tasks",
  "date": "2026-12-16",
  "document": "tasks.md",
  "document_sha256": "…",
  "references": {"spec.md": "…", "plan.md": "…"},
  "verdict": "needs_revision",
  "reviewers": ["gpt-6.2-sol"],
  "files_opened": ["tools/codereview.py"],
  "stopped_early": false,
  "counts": {"critical": 0, "high": 2, "medium": 3, "low": 1}
}
```

## How the gate uses the verdict

The verdict describes the version that was reviewed. The gate decides whether to move on:

- `READY` and independent, with the document and its references unchanged: proceed. If the review stopped early, say so
- `NEEDS REVISION`: proceed once every blocking finding is fixed or rejected with a reason. The gate says the fixed version was not re-reviewed
- `NOT REVIEWED`, or not independent: do not call it a pass. Stop and let the user decide whether to continue
- Checks not performed: shown beside the verdict. The gate supplies the standard documents itself, so a missing one is a problem to report

## Errors and questions

| Situation | Result | Model called? |
|-----------|--------|---------------|
| Target or document unclear | Question listing the choices | No |
| Invalid or relative path | Existing path error | No |
| A folder instead of a file | Error naming it | No |
| Document empty, unfilled or too large | `NOT REVIEWED` with the reason | No |
| No outside reviewer configured or available | `NOT REVIEWED` with the reason | No |
| Every reviewer failed or timed out | `NOT REVIEWED` with the reason | Yes |
| First answer still malformed after one repair | `NOT REVIEWED`. The raw answer is attached for the caller to read, marked as not a verdict | Yes |
