# Research: Targeted Reviews for Every Spec Kit Stage

**Feature**: `002-speckit-stage-reviews` | **Date**: 2026-12-16

This replaces the first version, which designed a three-model debate. Part 1 is the evidence for dropping it. Part 2 holds the design decisions.

# Part 1: Evidence

## E-001: Does debate help?

**Finding: not reliably, and it costs several times more.**

- The user ran code review benchmarks using Martian's open-source Code Review Bench. A single outside model did slightly better than models arguing, at lower cost. The run was on another computer, so its details are not recorded here.
- A synthesis of nine studies found multi-agent systems averaged 4.2 points *below* single models given repeated samples or a matched budget ([PACE, arXiv 2611.17610](https://arxiv.org/pdf/2611.17610)).
- On 100 real pull requests, a reviewer arguing with a critic scored F1 0.457, against 0.495 for one reviewer and 0.503 for two independent reviewers. A version that forced each objection to cite evidence reached 0.533. No significance tests were reported, and every agent was the same model ([Adversarial Review, arXiv 2608.18167](https://arxiv.org/html/2608.18167)).
- The best case for debate is mixing different models, which beat the stronger of its two models in three of four setups. The baseline there was a single pass, not a matched budget ([arXiv 2502.08788](https://arxiv.org/pdf/2502.08788), as re-analyzed in PACE).

## E-002: Does a reviewer from a different company help?

**Finding: for documents, probably yes.**

The closest study planted 150 errors in 30 pieces written by Claude ([arXiv 2610.01471](https://arxiv.org/html/2610.01471v1)):

- On documents, all six outside-model setups (F1 30.1 to 42.1) beat all four Claude setups (17.4 to 24.5).
- On code, Claude reviewing in a fresh session did slightly better (40.7 against 37.2).
- Overall, the best outside model and a fresh Claude session were not significantly different.

## E-003: Does a second or third reviewer help?

**Finding: a second somewhat, a third barely.**

- Same study: one Claude and one outside review together found 56.7% of errors, against 42.7% for two Claude reviews. Adding a third model gave 58.0%.
- GitHub, at the same $3 budget per pull request: mixing models from two companies caught 66.2% of critical bugs, against 61.3% for the best single model repeated ([GitHub](https://blog.github.com/ai-and-ml/github-copilot/more-agents-fewer-blind-spots-inside-github-copilot-code-review/)). This is GitHub's own benchmark of its own product.
- One developer's log of 11 three-way reviews found little overlap between models: 105 of 140 confirmed issues came from a single reviewer ([Metavert](https://meditations.metavert.io/p/multi-agent-code-review)). Small sample.

In this workflow Claude already checks every finding against the source, so one outside reviewer plus Claude is already a pair.

## E-004: Does reviewer strength matter?

**Finding: probably more than the number of reviewers.** In E-002's study, scores rose with model strength, and the weakest outside model did no better than Claude reviewing itself. Strength and company were not separated. The first design included MiniMax M4 for variety, which this argues against.

## E-005: What the evidence does not show

- **No study tested specifications, plans or task lists.** The nearest is ten tutorials with planted errors, in Korean, by one author, not peer reviewed.
- **Code review benchmarks have limits.** Martian's fixed set has 50 pull requests, and its paper reports about ±4.1 points on recall in one experiment, so small differences are ties. It also found at least 41 clusters of likely real problems missing from the answer key, which count as false alarms and penalize setups that find more ([arXiv 2611.26942](https://arxiv.org/pdf/2611.26942)).
- **If the user's benchmark ran through PAL, debate was handicapped** by the bugs in R-008 and R-009. The published evidence points the same way, so this is not a reason to keep debate.
- **One paper was set aside.** [arXiv 2606.15689](https://arxiv.org/pdf/2606.15689) says combining models hurts, but reports lower recall for two models' combined findings than for one of them alone, which is impossible for a true union.
- **On this project**: two single-model reviews, by `gpt-6.2-sol`, raised 9 and 13 findings on this feature's own spec and plan. Most held up when checked, including two serious design flaws. This is an anecdote, not a measurement.

Hence User Story 6: measure on our own documents.

## E-006: Should the reviewer open other files itself?

**Finding: it helps a reviewer check its suspicions, but one left to roam misses more.**

- One study compared reviewers given no extra context with reviewers that could explore the repository through Claude Code, on 200 pull requests ([AACR-Bench, arXiv 2601.19494](https://arxiv.org/html/2601.19494v1)). All five models found far less when exploring. Claude Sonnet 4.5 went from 42.9% of problems to 10.1%, while its precision rose from 8.7% to 39.9%. Its combined score improved slightly; the other four got worse. The authors suspect tunnel vision.
- Limits: no significance tests that we found, no explanation of how the non-Claude models were run inside Claude Code, and an answer key built partly from Claude Code's own output.
- GitHub gave its reviewer different exploration tools, and cost rose while useful comments fell. It was "browsing a repository instead of investigating a pull request". Telling it to start from the change, search narrowly, then read exact evidence cut cost by about 20% against the previous version, at the same quality ([GitHub](https://blog.github.com/ai-and-ml/github-copilot/better-tools-made-copilot-code-review-worse-heres-how-we-actually-improved-it/)).
- GitHub also credits its move to a reviewer that gathers its own context with 8.1% more positive feedback ([GitHub](https://blog.github.com/ai-and-ml/github-copilot/60-million-copilot-code-reviews-and-counting/)). Both are GitHub's measurements of its own product.

All of this is about code. The user wants reviewers to follow hunches, and the evidence shapes how: a full review first, then targeted lookups (R-011).

# Part 2: Design decisions

## R-001: Where it plugs in

- **Decision**: Add a `review_target` parameter to `codereview`. `CodeReviewTool.execute_workflow` resolves the target first; document targets go to a new `tools/stage_review` package, and code falls through unchanged.
- **Rationale**: The request is to update the code review facility, and the constitution keeps upstream tool names. Branching before any workflow state is touched protects existing code reviews (SC-009). Living under `tools/` means it is packaged without changes.
- **Alternatives considered**: A new tool (splits one facility in two). A focus note on `analyze` (today's approach: no stage rubric, no verdict, and the caller's own findings are shown to the reviewer).

## R-002: Choosing the reviewer

- **Decision**: A new setting, `STAGE_REVIEW_MODELS`, lists reviewers in order of preference: `gpt-6.2-sol`, then `gemini-4-neon`. The first one available from a different family than the author is used. If the user names a model, that one is used. For a second opinion, review again and name another model (R-013).
- **Rationale**: E-002 and E-004. Sol scores 57 on the Artificial Analysis index at $1.01 per task; Neon 62 at $6.44; GPT-6.2 Astra 62 at $4.00. Sol did the two reviews in E-005. Whether a stronger model is worth its price is measured in R-007.
- **Detail**: The server replaces `auto` with a concrete model before the tool runs, so it will also pass along that the choice was automatic. The same applies when no model was sent. Otherwise every request would look as if the user had named a model.
- **Families**: `utils/model_family.py` maps a model ID to its company by name, then by the vendor prefix of an OpenRouter ID. A model of unknown family is never chosen automatically; if the user names one, the report says its independence is not verified.

## R-003: Structured findings, verdict in code

- **Decision**: The reviewer returns JSON. Code computes the verdict from severities and renders the report. Each finding's quote is looked up in the document; if it is missing, the finding is marked "quote not found", not dropped.
- **Rationale**: FR-021 is a rule, so the same findings must always give the same verdict. The quote check is a cheap guard against invented findings.
- **Malformed output**: one repair request, then "not reviewed" with the raw answer attached, so the caller can still read a useful review that was only badly formatted.

## R-004: What the reviewer starts with

- **Decision**: The document under review, then reference files, whole or not at all, within the reviewer's context window. Missing and omitted files are named in both the prompt and the report. Documents are marked as data, with instructions inside them to be ignored.
- **Not sent**: The caller's `findings`. The schema still requires the field.
- **Size**: All of feature 001's documents plus the constitution come to about 32,000 tokens, so omissions should be rare.

## R-005: Time and failure

- **Decision**: One overall time limit, 10 minutes by default. The first answer gets one repair or one fallback. Once there is a usable answer, any later failure ends the review with the findings so far. A timeout is not retried, because the abandoned call keeps running and is still billed.
- **Rationale**: Real reviews of these documents took 108 to 130 seconds in one call. Lookup rounds add to that by an amount not yet measured, so the 8-minute target in SC-006 and the 10-minute limit are estimates to correct in step 6.

## R-006: Records

- **Decision**: One event per request in `logs/evaluation.jsonl`, so repairs and failed attempts are counted too. `task_type` is `codereview-spec`, `codereview-plan` or `codereview-tasks`. A colon would break `compare_models`, which splits its group names on one.
- **Rationale**: `compare_models` already groups by model and task type. It adds up token counts and crashes on the null we log when a provider reports no usage, so it needs a small fix. It also puts the task type in the `model` field when grouping by task type, and is missing when debate is off. Both are fixed too, because Principle V requires these queries to work. For the history of a single review, read the log or the record saved with the feature. The server log has the full error when a request fails.

## R-007: Measuring it

- **Decision**: A committed test set and an on-demand script that runs each of these three times per document:
  1. General-purpose `analyze` with `gpt-6.2-sol`, asked the way today's gate asks it (baseline for SC-001)
  2. The new review with `gpt-6.2-sol`, the provisional default
  3. The new review with `gemini-4-neon`
  4. The new review with `gpt-6.2-astra`
- **Test set**: One small project with real code, and a list of planted defects. Each defect is a passage of the project and what replaces it, so the answer key is also the definition of the test documents, and can be read as a list of before and after. The script builds each test project from the two.
- **What the project holds**: Only what would exist at that stage. A project for a specification review has no plan to peek at.
- **Keeping the answers hidden**: Test projects are built in a temporary folder outside this repository, with neutral names, and put under git there. Otherwise a reviewer that can open project files could find the answer key.
- **Lookups**: Each finding records the round it came from, so every run also shows what lookups added or lost (SC-011), without extra calls.
- **Scoring**: The runs give about 1,000 findings, too many to judge by hand. A model from neither reviewer's company (Claude) matches them to the planted defects and groups the rest into distinct claims. A person judges each distinct claim once, and checks a random sample of the matches. Neither sees which setup a finding came from. If more than 1 in 10 sampled matches is wrong, the matching is redone by hand.
- **Also reported**: How often a planted blocker is rated as one, and how often a clean document is blocked. In trials the same mistake was rated high in one run and medium in the next.
- **Time**: The test documents are small, so SC-006 is measured on this repository's feature 001.
- **Cost**: Paid calls, so it is not part of the unit tests. About 75 reviews: roughly $19 going by the trials so far, and at most $131 if every one uses every lookup, plus about $5 for the judge. The script prints an estimate and runs only when told to. Finished runs are saved, so stopping and starting again costs nothing.

## R-008: Files visible in every round (done)

Found while designing the debate version, and fixed on this branch at the user's request.

- **What was wrong**: Workflow tools embedded files only in the first debate round. Later rounds and the combining model never saw them. `thinkdeep`, `docgen` and `tracer` accepted files but never showed them to debating models. Compressing a long follow-up session could drop them.
- **What changed**: Each model keeps the exact prompt it was first sent; the combining model gets the same file versions; a model whose files cannot be read is reported as failed.
- **Tests**: `tests/test_debate_file_visibility.py`

## R-009: A review no longer starts with an earlier review's files (done)

- **What was wrong**: Workflow tools live as long as the server and never reset, so each review carried the files and notes of every earlier one. Also present in upstream PAL.
- **What changed**: Step 1 without a `continuation_id` starts clean.
- **Tests**: `tests/test_workflow_state_isolation.py`

## R-010: Rate limits and circuit breakers

- **Decision**: A small shared registry in `resilience/` builds one rate limiter and one circuit breaker per provider from the existing settings, and stage reviews use them.
- **Rationale**: Principle VI requires both, and the constitution does not let a plan waive a rule. The classes and settings already exist; nothing creates them today. Other tools are left alone.

## R-011: How the reviewer follows a hunch

- **Decision**: The reviewer asks for lookups in its JSON answer. The server runs them and sends back the results, for up to 6 rounds. The first answer must be a complete review, and its findings are kept unless the reviewer withdraws them with a reason.
- **Rationale**:
  - Reviewing first protects against the tunnel vision in E-006, and means a timeout partway still leaves a full review.
  - Asking in text works with every provider the same way. Principle IV defers translating each company's own tool-calling format.
  - The server decides what may be opened, so one set of rules and tests covers every model.
- **Access**: Git's own list of project files, minus files git ignores but still tracks, secret names, and files containing recognizable keys. Starting from git's list keeps out `.env`, logs and virtual environments without listing them one by one.
- **First live use**: On this feature's own specification, `gpt-6.2-sol` used all 6 rounds in 7.4 minutes and about $0.78, against 1.7 minutes and $0.09 without lookups. Four of its 18 findings came from lookups, and one was withdrawn after it read the data model. Most of the time goes on writing the whole review again each round.
- **In code reviews**: The answer there is prose, not JSON. The reviewer adds its lookups as a JSON block at the end, and code cannot tell whether a finding was dropped between answers. So the result holds the final review and, when lookups ran, the first one as well.
- **Limits**: 6 rounds and 60,000 tokens are starting guesses, about twice the size of a typical document set. Step 6 sets them from real use.
- **Alternatives considered**:
  - *Run the Codex or Gemini command-line tool through `clink`*. They already explore on their own. But Codex's read-only mode only blocks writing: in a test with dummy files it read a `.env` and a file outside the project. This would also tie reviews to the companies that offer such a tool.
  - *Have Claude fetch what the reviewer asks for*, as in feature 001. Each step of a hunch would need another round trip, and Claude would decide what the reviewer sees.
  - *Send more files up front*. Nobody can guess what a reviewer will suspect, and one study found that adding fixed context lowered detection for all eight models tested ([arXiv 2603.26130](https://arxiv.org/html/2603.26130v1), one author, not peer reviewed).

## R-012: Token counts from the Responses endpoint (done)

- **What was wrong**: They were always recorded as 0 for models on OpenAI's Responses endpoint, which includes the default reviewer. The evaluation's cost figures depend on them.
- **Tests**: `tests/test_responses_usage.py`

## R-013: No second reviewer in the same request

- **Decision**: Withdrawn before it was built, at the user's question.
- **Rationale**: Asking for another review and naming another model already gives an independent second opinion. The evidence for a second reviewer (E-003) is modest and not about these documents, and Claude already checks every finding. The option would have added code, tests and evaluation runs to save one request.

## Found along the way, not fixed here

1. **Code review defaulted to a three-model panel** in the server instructions. Changed on 2026-12-16 to one outside reviewer, at the user's request.
2. **Automatic escalation never runs.** The five tools it is meant for do not use the code path that checks it. Principle II now rules it out, so it could be removed.
3. Workflow debates have no round 1 time limit and log zero tokens and latency for it.
4. Single-model `thinkdeep` accepts files but does not show them to the model.
5. Images reach debating models in round 1 only.
6. Code review's `focus_on`, `standards` and `review_type` are stored after the outside review has run, so in a one-step review they do not reach the reviewer.
7. `pyproject.toml` does not package `debate`, `sessions`, `evaluation` or `resilience`. This feature adds all four: it uses the last two, and they and the server import the others.
8. `clink` started Codex with its sandbox and approval prompts off, and Gemini with every action approved, so either could change files. Changed on 2026-12-16 to read-only, at the user's request. They can still read secrets.
