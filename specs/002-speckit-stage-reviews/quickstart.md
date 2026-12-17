# Quickstart: Spec Kit Stage Reviews

Restart Claude Code after updating the server, so it loads the new options.

## Review a document

> Review the spec in specs/002-speckit-stage-reviews with PAL

One strong model from another company reads the document with its reference material and returns findings and a verdict. If it suspects something, it opens other project files to check, and the report lists them. Expect about 2 minutes when it opens nothing, and up to 10 when it follows several leads. Claude Code moves calls longer than 2 minutes to the background and reports back; do not restart it meanwhile.

## Read the result

- **READY**: no critical or high flaws.
- **NEEDS REVISION**: the listed flaws block the next stage, until each is fixed or rejected with a reason.
- **NOT REVIEWED**: something prevented the review. This is never a pass.

**Flaws** say what goes wrong if the document is followed as it is, and what to change. Each is fixed or rejected with a reason. **Suggestions** are what the reviewer would have done differently. Ignore any you like.

## Adjust one review

- Different model: "review it with gemini-4-neon"
- Expensive to get wrong: review it, then "review it again with gemini-4-neon"
- Keep other files private: "review it without opening other files". This also works for code reviews, where a single reviewer can now open files too
- After revising: "re-review and check the earlier findings"

Change the default reviewers with `STAGE_REVIEW_MODELS` in `.env`. The limits on time and lookups are there too.

The reviewer can only read. It never sees `.env`, key files, files git ignores, or anything outside the project.

## Automatic reviews

With the PAL gates installed in a project, `/speckit.specify`, `/speckit.plan` and `/speckit.tasks` each run the matching review when they finish. Claude checks each finding, fixes the clear ones, and asks you about the rest.

What was found, and what became of it, is saved in the feature's `reviews/` folder. Each stage is reviewed once: the fixed version is not reviewed again unless you ask.

The gate is the skill in `integrations/speckit-pal-review/`. To install or update it:

```bash
cp integrations/speckit-pal-review/SKILL.md ~/.claude/skills/speckit-pal-review/SKILL.md
```

It serves every project with the gates, and needs a PAL server that has these reviews. With an older one it stops and says so. After updating PAL, restart every open Claude Code session.

## Verify the feature

First copy the test projects out of this repository, so the reviewer cannot find the answer key:

```bash
python scripts/evaluate_stage_reviews.py prepare --out /tmp/stage-review-check
```

1. Review the spec in `/tmp/stage-review-check/spec-defects/`: the contradiction, missing error case and unmeasurable criterion appear, and the verdict is NEEDS REVISION.
2. Review the one in `/tmp/stage-review-check/spec-clean/`: none of the planted mistakes appear. It may still be blocked, as the sample has some real flaws of its own.
3. Run a code review with a `spec.md` attached: it is still a code review.
4. Remove the OpenAI key and review again: the report names the fallback reviewer.
5. Review the plan in `/tmp/stage-review-check/plan-defects/` without listing any source file: the report shows the false claim about existing code, and the file the reviewer opened to find it.
6. Run `./code_quality_checks.sh`.
