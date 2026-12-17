"""Choosing a reviewer, and what happens when one fails."""

import pytest

import config
from tests.stage_review_helpers import answer, finding, models, spec_file  # noqa: F401
from tools.stage_review.models import StageReviewRequest
from tools.stage_review.reviewer import AnswerFormatError, parse_answer, run_stage_review
from tools.stage_review.stages import STAGES

SOL, NEON, OPUS = "gpt-6.2-sol", "gemini-4-neon", "anthropic/claude-opus-5.5"


async def _review(spec_file, **extra):  # noqa: F811
    return await run_stage_review(StageReviewRequest(stage="spec", primary_document=str(spec_file), **extra))


@pytest.mark.asyncio
class TestChoosing:
    async def test_first_choice_is_used_once(self, models, spec_file):  # noqa: F811
        models.add(SOL, answer(finding())).add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL]
        review = result.reviews[0]
        assert (review.model, review.family, review.independence, review.fallback) == (
            SOL,
            "openai",
            "independent",
            False,
        )

    async def test_the_authors_company_is_skipped(self, models, spec_file, monkeypatch):  # noqa: F811
        monkeypatch.setattr(config, "STAGE_REVIEW_MODELS", [OPUS, SOL, NEON])
        models.add(OPUS, answer()).add(SOL, answer()).add(NEON, answer())
        await _review(spec_file)
        await _review(spec_file, author_family="openai")
        assert models.models_called == [SOL, OPUS]

    async def test_unknown_companies_are_never_chosen(self, models, spec_file, monkeypatch):  # noqa: F811
        monkeypatch.setattr(config, "STAGE_REVIEW_MODELS", ["mystery-1"])
        models.add("mystery-1", answer())
        result = await _review(spec_file)
        assert result.verdict == "not_reviewed" and models.requests == []

    async def test_a_model_without_a_key_is_skipped(self, models, spec_file):  # noqa: F811
        models.add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [NEON]
        assert result.reviews[0].fallback

    @pytest.mark.parametrize("model, independence", [(OPUS, "same_family"), ("mystery-1", "not_verified")])
    async def test_a_named_model_is_used_and_marked(self, models, spec_file, model, independence):  # noqa: F811
        models.add(SOL, answer()).add(model, answer())
        result = await _review(spec_file, named_model=model)
        assert models.models_called == [model]
        assert result.reviews[0].independence == independence

    async def test_a_named_model_is_not_replaced(self, models, spec_file):  # noqa: F811
        """The user chose where the document goes, so it is not sent anywhere else."""
        models.add(SOL, answer()).add(NEON, RuntimeError("down"))
        result = await _review(spec_file, named_model=NEON)
        assert models.models_called == [NEON]
        assert result.verdict == "not_reviewed"

    async def test_a_broken_candidate_does_not_stop_the_others(self, models, spec_file, monkeypatch):  # noqa: F811
        from providers.registry import ModelProviderRegistry

        working = models.get_provider_for_model

        def lookup(model):
            if model == NEON:
                raise RuntimeError("misconfigured")
            return working(model)

        monkeypatch.setattr(ModelProviderRegistry, "get_provider_for_model", lookup)
        models.add(SOL, answer())
        assert (await _review(spec_file)).verdict == "ready"

    async def test_bad_paths_are_reported_even_without_a_reviewer(self, models, spec_file):  # noqa: F811
        with pytest.raises(ValueError, match="folders"):
            await _review(spec_file, references=[str(spec_file.parent)])

    async def test_opting_out_sends_nothing(self, models, spec_file):  # noqa: F811
        models.add(SOL, answer())
        result = await _review(spec_file, outside_review_allowed=False)
        assert result.verdict == "not_reviewed" and models.requests == []

    async def test_an_unreviewable_document_is_not_sent(self, models, spec_file):  # noqa: F811
        models.add(SOL, answer())
        spec_file.write_text("")
        result = await _review(spec_file)
        assert result.verdict == "not_reviewed" and "empty" in result.reason
        assert models.requests == []


@pytest.mark.asyncio
class TestFailures:
    """The first-answer table in the tool contract."""

    async def test_malformed_then_repaired(self, models, spec_file):  # noqa: F811
        models.add(SOL, '{"findings": [{"severity": "awful"}]}', answer(finding())).add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL, SOL]
        assert result.verdict == "needs_revision"
        repair = models.requests[1][2]
        assert "awful" in repair and "severity" in repair
        assert repair.startswith(models.requests[0][2])  # Same text first, so caching can work

    async def test_malformed_twice(self, models, spec_file):  # noqa: F811
        models.add(SOL, "It looks good to me!", "Still good!").add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL, SOL]
        assert result.verdict == "not_reviewed"
        assert result.reviews[0].error_type == "malformed_answer"
        assert result.reviews[0].raw_answer == "Still good!"

    async def test_provider_error_uses_the_fallback(self, models, spec_file):  # noqa: F811
        models.add(SOL, RuntimeError("down")).add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL, NEON]
        assert models.requests[0][1:] == models.requests[1][1:]
        assert result.verdict == "ready"
        assert (result.reviews[0].model, result.reviews[0].fallback) == (NEON, True)

    @pytest.mark.parametrize("second", [RuntimeError("down too"), "not json"])
    async def test_never_more_than_two_requests(self, models, spec_file, second):  # noqa: F811
        models.add(SOL, RuntimeError("down")).add(NEON, second, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL, NEON]
        assert result.verdict == "not_reviewed"

    async def test_no_fallback_when_little_time_is_left(self, models, spec_file, monkeypatch):  # noqa: F811
        monkeypatch.setattr(config, "STAGE_REVIEW_TIMEOUT_SECONDS", 60)
        models.add(SOL, RuntimeError("down")).add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL]
        assert result.verdict == "not_reviewed"

    async def test_no_fallback_that_cannot_hold_the_material(self, models, spec_file):  # noqa: F811
        models.add(SOL, RuntimeError("down")).add(NEON, answer())
        models.windows[NEON] = 50
        result = await _review(spec_file)
        assert models.models_called == [SOL]
        assert result.verdict == "not_reviewed"

    async def test_a_request_too_long_for_the_model_is_not_sent(self, models, spec_file):  # noqa: F811
        models.windows[SOL] = 4_000
        models.add(SOL, answer())
        result = await _review(spec_file, focus_note="look closely " * 5_000)
        assert models.requests == []
        assert result.verdict == "not_reviewed"
        assert result.reviews[0].error_type == "request_too_long"

    async def test_a_timeout_is_not_retried(self, models, spec_file, monkeypatch):  # noqa: F811
        monkeypatch.setattr(config, "STAGE_REVIEW_TIMEOUT_SECONDS", 0.1)
        models.add(SOL, 0.5).add(NEON, answer())
        result = await _review(spec_file)
        assert models.models_called == [SOL]
        assert result.verdict == "not_reviewed"
        assert result.reviews[0].error_type == "timeout"


@pytest.mark.asyncio
class TestPrompt:
    async def test_holds_the_document_references_and_rubric(self, models, spec_file):  # noqa: F811
        constitution = spec_file.parent / "constitution.md"
        constitution.write_text("# Constitution\n\nAlways encrypt.\n")
        models.add(SOL, answer())
        await _review(spec_file, references=[str(constitution)], focus_note="Look hard at privacy")

        _, system, prompt = models.requests[0]
        for area in STAGES["spec"].focus_areas:
            assert area.id in system and area.title in system
        assert "FR-001" in prompt and "Always encrypt." in prompt and "Look hard at privacy" in prompt
        assert "[NEEDS CLARIFICATION" in system
        assert str(spec_file.parent) not in prompt  # Folder names on this computer stay here

    async def test_missing_material_is_named(self, models, spec_file):  # noqa: F811
        models.add(SOL, answer())
        await _review(spec_file)
        assert "constitution" in models.requests[0][2]

    async def test_checks_lost_with_an_omitted_reference_are_named(self, models, spec_file):  # noqa: F811
        constitution = spec_file.parent / "constitution.md"
        constitution.write_bytes(b"\x00")
        models.add(SOL, answer())
        await _review(spec_file, references=[str(constitution)])
        assert "respects the project's own rules" in models.requests[0][2]


class TestParsing:
    def _parse(self, text):
        return parse_answer(text, STAGES["spec"]).findings

    def test_accepts_fences_and_surrounding_text(self):
        assert len(self._parse(f"Here it is:\n```json\n{answer(finding())}\n```\nDone")) == 1

    def test_accepts_no_findings(self):
        assert self._parse('{"findings": []}') == []

    def test_omissions_need_no_quote(self):
        assert self._parse(answer(finding(quote=None)))[0].quote is None

    @pytest.mark.parametrize(
        "text, problem",
        [
            ("", "JSON"),
            ("no json here", "JSON"),
            ("[]", "JSON object"),
            ("{}", "findings"),
            ('{"findings": "none"}', "findings"),
            ('{"findings": ["bad"]}', "object"),
            (answer(finding(severity="blocker")), "blocker"),
            (answer(finding(focus_area="traceability")), "traceability"),
            (answer(finding(problem="")), "problem"),
            (answer(finding(remedy=None)), "remedy"),
            (answer(finding(consequence=" ")), "consequence"),
            (answer(finding(requirement_ids="FR-001")), "requirement_ids"),
            (answer(finding(requirement_ids="")), "requirement_ids"),
            ('{"findings": [' + "9" * 5_000 + "]}", "JSON"),
            ('{"findings": ' + "[" * 100_000 + "]" * 100_000 + "}", "JSON"),
        ],
    )
    def test_reports_what_is_wrong(self, text, problem):
        with pytest.raises(AnswerFormatError) as error:
            self._parse(text)
        assert any(problem in p for p in error.value.problems)
