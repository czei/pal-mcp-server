# Data Model: Targeted Reviews for Every Spec Kit Stage

Types live in `tools/stage_review/models.py`. Nothing is kept between reviews except one log line each.

## StageDefinition (fixed, in `stages.py`)

| Field | Notes |
|-------|-------|
| `stage` | `spec`, `plan` or `tasks` |
| `standard_name` | `spec.md`, `plan.md`, `tasks.md` |
| `focus_areas` | Three, each with an ID, a title and what to look for |
| `expected_references` | Each with the checks that depend on it |
| `out_of_scope` | What belongs to a later stage |

| Stage | Focus area IDs | Expected references |
|-------|----------------|---------------------|
| `spec` | `completeness`, `consistency`, `testability` | Original request (the Input line or a file), constitution |
| `plan` | `architecture_fit`, `risk_sequencing`, `security_data` | Spec, constitution. Design documents and source files are used when supplied or looked up, but not every plan has them, so they are not reported as missing |
| `tasks` | `traceability`, `decomposition`, `ordering_parallelism` | Spec, plan |

## StageReviewRequest

| Field | Rules |
|-------|-------|
| `stage` | From the target rules in the tool contract |
| `primary_document` | Exactly one absolute path |
| `references` | `relevant_files` minus the primary |
| `focus_note` | Optional; adds to the focus areas |
| `named_model` | Set only when the user chose a model |
| `author_family` | Default `anthropic` |
| `prior_findings` | Optional list of `id`, `severity`, `location`, `problem` |
| `allow_lookups` | Default true; off when the project is not under git |
| `outside_review_allowed` | False when the caller opted out; nothing is sent |

## ReviewMaterial

| Field | Notes |
|-------|-------|
| `primary` | Path, content with line numbers, SHA-256 of the original bytes |
| `references` | Included whole, each with the SHA-256 of its original bytes |
| `omitted` | Path and reason: did not fit, or could not be read |
| `missing` | Expected but not supplied, with the checks affected |

## ProjectAccess (in `tools/project_lookup`)

| Field | Notes |
|-------|-------|
| `root` | Top folder of the innermost git project that holds the document. Never the home folder |
| `allowed` | Files git tracks or would track, fixed when the review starts |
| `limits` | Rounds, lookups per round, tokens, deadline |

A path is checked again after links are resolved, each time it is opened.

## Lookup

| Field | Notes |
|-------|-------|
| `kind` | `find`, `search` or `read` |
| `target` | Pattern, text or path, with optional line range |
| `why` | Given by the reviewer |
| `round` | 1 to 6 |
| `outcome` | `ok`, `refused`, `not_found` or `over_limit` |
| `tokens` | Size of the result |

## Finding

| Field | Rules |
|-------|-------|
| `id` | Assigned by code: `F1`, `F2` |
| `severity` | `critical`, `high`, `medium`, `low` |
| `focus_area` | Must belong to the stage |
| `location` | Heading or line |
| `quote` | Short and exact; absent for omissions |
| `quote_found` | Set by code, from the documents and any opened files |
| `first_round` | 0 for the first answer. Shows which findings came from lookups |
| `requirement_ids` | The requirements concerned |
| `coverage_gap` | True if the document leaves out something an earlier one calls for. Listed under "Coverage gaps" |
| `problem`, `consequence`, `remedy` | Required. `consequence` is what goes wrong if the document is followed as it is |

## Suggestion

| Field | Rules |
|-------|-------|
| `text` | Required. One without it is dropped |
| `location`, `benefit` | Optional |

The report numbers them `S1`, `S2`. They have no severity.

## Review (one per reviewer)

| Field | Notes |
|-------|-------|
| `model`, `family` | |
| `independence` | `independent`, `same_family`, `not_verified`. The last two only when the user named the model |
| `fallback` | True if the preferred reviewer was unavailable |
| `findings` | Sorted by severity, then document order |
| `prior_status` | `resolved`, `not_resolved` or `unclear` per earlier finding |
| `first_findings` | Unchanged copy of the first usable answer's findings. Used by the evaluation, not shown in the report |
| `withdrawn` | Dropped findings with reasons |
| `suggestions` | From the latest answer that lists any. They never affect the verdict |
| `lookups` | In order; the report lists files opened and refusals |
| `stopped_early` | Limit, timeout or error partway |
| `error_type` | Set if the review failed |
| `usage`, `duration_ms` | |

## StageReviewResult

| Field | Notes |
|-------|-------|
| `verdict` | `ready`, `needs_revision`, `not_reviewed` |
| `blocking` | IDs of critical and high findings from any reviewer |
| `reviews` | One, or none if nothing was sent |
| `unperformed_checks` | From missing and omitted material, and the reviewer's open checks |

**Verdict rules, in order**

1. Document missing, empty, an unfilled template (both its title and its branch or input placeholder are still there) or too large; or no usable review: `not_reviewed`, with the reason
2. Any critical or high finding: `needs_revision`
3. Otherwise: `ready`

## Log event (one line per request)

`event` (`stage_review`), `attempt` (`first`, `repair`, `fallback`, `lookup`), `round`, number and size of lookups by outcome, `timestamp`, `session_id`, `trace_id`, `model`, `provider`, `task_type`, `status`, token counts, `latency_ms`, `error_type`, `stage`, `document_sha256`; and on the line that completes the review, `verdict` and `counts` by severity, focus area and first round. Usage is null, not zero, when the provider does not report it. Lines of one review share a `trace_id`.

The evaluation log holds figures only, to keep it easy to query. The conversation itself is in the server log.
