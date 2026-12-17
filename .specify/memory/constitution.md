<!--
Sync Impact Report:
- Version change: 1.1.0 → 1.2.0 → 1.3.0 → 2.0.0 → 2.1.0 → 3.0.0 (all 2026-12-16)
- Modified in 3.0.0 (MAJOR: one rule of a principle reversed):
  - V. Evaluation From Day One — models are chosen by measured quality for the cost. Replaces
    "optimize for outcome quality, not cost — use the most capable model available"
  - Rationale: the old rule required the costliest model whether or not it did better, while
    the rest of the principle says model choice should rest on data
  - Impact: specs/002-speckit-stage-reviews now complies. Existing model choices stand, and
    are provisional until measured
- Modified in 2.1.0 (MINOR: permits something new; nothing that complied before stops complying):
  - IV. Asymmetric Architecture — outside reviewers can follow hunches. They may have the
    server search and open project files the caller did not list, read-only and excluding
    secrets. Replaces the 1.3.0 rule that the server must not open unlisted files
  - Rationale: the maintainer wants reviewers to pursue what they suspect. The 1.3.0 wording
    ruled that out. Evidence and design: specs/002-speckit-stage-reviews/research.md E-006, R-011
  - Impact: specs/002-speckit-stage-reviews updated; no existing code does this yet
- Modified in 2.0.0 (MAJOR: two principles redefined):
  - I. Cognitive Diversity Through Model Variety → I. Independent Review by a Different
    Model Family. One strong outside reviewer replaces the multi-model panel as the default
  - II. Adaptive Review Intensity → II. Review Intensity Follows Evidence. Debate is no
    longer the default, or an automatic escalation, for anything
  - Rationale: the maintainer's own code review benchmark showed no gain from debate, and
    published studies agree. Evidence, with its limits: specs/002-speckit-stage-reviews/research.md
  - This supersedes the 1.2.0 change, which had put task lists under full debate
- Modified in 1.3.0:
  - IV. Asymmetric Architecture — the server may read files the caller explicitly lists, so
    reviewers can see what they review. Matches how every file-based tool already works
- Wording aligned with Principle I, no change in meaning: one line each in III and IV
- Principles unchanged: VI, VII
- Impact on existing code and artifacts:
  - specs/002-speckit-stage-reviews — rewritten to match
  - server.py caller instructions and CLAUDE.md — ✅ code review now defaults to one outside
    reviewer
  - conf/cli_clients — ✅ clink now starts its command-line tools read-only, as Principle IV
    requires
  - The escalation settings describe promoting reviews to debate, which conflicts with
    Principle II. The code behind them never runs — ⚠ pending removal
  - Debate features stay available on request
- Templates: plan, spec and tasks templates — ✅ no change needed
- Follow-up TODOs: the pending item above
-->

# PAL MCP Server Constitution

## Core Principles

### I. Independent Review by a Different Model Family

The most useful second opinion comes from one strong model built by a different company
than the one that did the work. Adding more models brings quickly shrinking returns, and
having them argue has not been shown to help.

- Work that needs review MUST, by default, go to one reviewer from a different model
  family than the model that produced it
- Reviewer strength comes before reviewer count. A weaker model MUST NOT be added for
  the sake of variety
- The reviewer MUST see the actual material under review, and SHOULD NOT be shown the
  calling agent's own conclusions about it
- When a second reviewer is used, it MUST come from a third family and MUST work
  independently of the first
- When reviewers disagree, both positions MUST be shown, never settled by vote
- The calling agent MUST check each finding against the source before acting on it
- If no outside reviewer is available, the work MUST be reported as not reviewed

### II. Review Intensity Follows Evidence

Spend review effort where measurement shows it pays. Conformance does not equal
correctness, so implementation needs review as well as design.

- **ONE OUTSIDE REVIEWER** (default): specifications, plans, Spec Kit task lists, code
  changes, root causes of hard bugs
- **SECOND INDEPENDENT REVIEWER** (on request): work where a missed defect is costly or
  hard to reverse, such as security, data migration or a large feature
- **DEBATE** (only when the user asks for it): never a default and never an automatic
  escalation
- **NO OUTSIDE REVIEW**: mechanical edits (renames, docs, simple wiring), builds, tests,
  git operations
- A costlier default MUST be justified by a measured improvement on this project's own
  material, against a simpler setup with a comparable budget
- Evidence that contradicts these defaults MUST lead to changing them

### III. Fork and Extend, Don't Rebuild

The project is a fork of PAL/Zen MCP Server (Apache 2.0, ~16,500 lines). Inherit
proven code and add only what is missing. Never rebuild functionality that already
exists and works.

- All existing prompt engineering (~15 structured prompt files) MUST be preserved
  and used as task-specific framing for reviews and debates
- All existing provider abstractions (7+ providers, 111+ models) MUST be inherited
- New capabilities (session state, evaluation, debate orchestration) MUST integrate
  with existing patterns — especially the `continuation_id` threading system
- Attribution to the original author (Fahad Gilani / Beehive Innovations) and
  NOTICE file preservation are Apache 2.0 license obligations, not optional

### IV. Asymmetric Architecture

Claude is the orchestrator and sole executor. Non-Claude models are text-only
advisors. This is a deliberate architectural choice, not a limitation.

- Claude teammates MUST have full tool access (file editing, bash, MCP tools) and
  participate in the agent team message/broadcast system
- Non-Claude models accessed via the fork MUST remain text-in/text-out advisors —
  they do not edit files, run commands, or touch the filesystem themselves
- Every model MUST be able to see the files the calling agent lists for it
- Outside reviewers MUST be able to follow a hunch: during a review they may ask the fork
  to find, search and read project files the caller did not list, and the fork answers
  without going back to the caller
- Those lookups MUST be read-only, stay inside the project under review, exclude secrets
  and files git ignores, and run within set limits. Every file opened MUST be reported to
  the user, who MUST be able to turn lookups off
- Outside of such lookups, the fork MUST read only files the calling agent lists
- One model writes; a model from another company reviews
- Tool use format translation across providers is explicitly deferred — normalize
  at contract level (same output format), not mechanism level (same tool schemas)

### V. Evaluation From Day One

Every model interaction MUST produce structured evaluation data. Model selection
without data is guesswork.

- Every interaction MUST log: model, provider, task type, token counts, latency,
  and status to JSONL
- Evaluation data MUST be preserved even when sessions are destroyed or expire
- The `compare_models` tool MUST enable querying by model, task type, or both
- Quality signals (follow-up rate, acceptance rate, follow-up depth) MUST be
  tracked to identify model-task affinities over time
- Models MUST be chosen by measured quality for the cost on the task at hand. A costlier
  model is worth using when it does measurably better at something that matters
- Until this project has its own measurements for a task, published results MAY be used,
  and the choice MUST be treated as provisional
- Small models are for latency-sensitive operations like session summarization

### VI. Provider Abstraction

Provider-specific code lives in exactly one place. Every tool works against
normalized interfaces.

- Each provider adapter MUST implement the `ModelProvider` ABC with
  `ModelCapabilities` and `ModelResponse`
- Provider-aware context compression MUST respect per-model context limits
  (128K–1M) — Gemini compresses later than Claude; each model gets the richest
  history its context window allows
- Rate limiting MUST be per-provider and shared across all agent team members
  (one MCP server process, one rate limiter per provider)
- Circuit breakers MUST prevent retrying consistently failing providers — one
  provider down MUST NOT kill the entire request

### VII. Quality Gates (NON-NEGOTIABLE)

All code changes MUST pass quality checks before merge. No exceptions.

- `./code_quality_checks.sh` MUST pass (ruff linting, black formatting, isort,
  unit tests) before any PR
- Integration tests (`./run_integration_tests.sh`) MUST pass for changes touching
  provider code, tool implementations, or session management
- Simulator tests (`communication_simulator_test.py --quick`) MUST pass for
  changes affecting tool behavior or conversation threading
- Security vulnerabilities (command injection, path traversal, OWASP top 10) MUST
  be caught and fixed immediately — never shipped knowingly

## Architectural Constraints

- **Language**: Python 3.12 — inherited from PAL/Zen; MUST NOT change language
- **Transport**: stdio — local child process, no network server, no hosted backend
- **State model**: In-memory sessions with stratified memory (pinned facts, working
  summary, recent verbatim exchanges, named checkpoints) — sessions are transient
  within a coding session; only evaluation data persists to disk
- **Summary strategy**: LLM-assisted compression (default) or deterministic template
  extraction (fallback) — constrained to structured field updates to prevent drift;
  MUST NOT contradict pinned facts
- **Session sharing**: One MCP server process shared across all agent team members —
  any teammate can follow up on any session via session ID
- **Tool naming**: Fork MUST use the same tool names as original PAL/Zen under a
  distinct server namespace — drop-in replacement by changing the namespace prefix
- **Self-contained**: Fork MUST NOT depend on an original PAL/Zen installation;
  single-model operation built in natively

## Development Workflow

- **Before changes**: Activate venv (`source .pal_venv/bin/activate`), run
  `./code_quality_checks.sh`, verify server health via logs
- **After changes**: Run quality checks, integration tests, quick simulator tests,
  check logs, restart Claude session for updated code
- **Before PR**: Final quality check, integration tests, quick simulator test suite,
  verify 100% pass rate
- **Upstream sync**: GitHub fork with periodic manual merges — upstream improvements
  incorporated on a controlled schedule, not automatically
- **Commit discipline**: Each commit MUST be atomic and pass all quality gates
  independently

## Governance

This constitution defines the non-negotiable architectural principles and quality
standards for the PAL MCP Server fork. It supersedes ad-hoc decisions and informal
conventions.

- **Amendments** require: (1) documented rationale, (2) impact assessment on
  existing code and artifacts, (3) version bump per semantic versioning
- **Compliance** is verified through quality gates (Principle VII) and code review
- **Runtime guidance** for day-to-day development lives in `CLAUDE.md` — this
  constitution governs architectural decisions and standards
- **Conflicts**: If a proposed change conflicts with a Core Principle, the change
  MUST either be modified to comply or the Principle MUST be formally amended first

**Version**: 3.0.0 | **Ratified**: 2026-03-22 | **Last Amended**: 2026-12-16
