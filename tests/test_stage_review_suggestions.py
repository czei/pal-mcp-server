"""Suggestions stay apart from flaws, and never decide anything."""

import json

import pytest

from tests.stage_review_helpers import answer, finding, models, spec_file  # noqa: F401
from tests.test_stage_review_lookups import look, spec  # noqa: F401
from tools.stage_review.models import StageReviewRequest
from tools.stage_review.report import render_report
from tools.stage_review.reviewer import run_stage_review

SOL = "gpt-6.2-sol"
PUSH = {"location": "FR-001", "suggestion": "Push locations instead of polling", "benefit": "Fresher data"}


async def _review(path, **extra):
    result = await run_stage_review(StageReviewRequest(stage="spec", primary_document=str(path), **extra))
    return result, render_report(result)


def _record(text):
    return json.loads(text.split("```json")[1].split("```")[0])


@pytest.mark.asyncio
async def test_they_have_their_own_section_and_ids(models, spec_file):  # noqa: F811
    models.add(SOL, answer(finding(), suggestions=[PUSH, {"suggestion": "Add a map"}]))
    result, text = await _review(spec_file)

    flaws, suggestions = text.split("## Suggestions")
    suggestions = suggestions.split("\n## ")[0]
    assert "F1" in flaws and "Push locations" not in flaws
    assert "**S1** (FR-001) Push locations instead of polling" in suggestions and "Fresher data" in suggestions
    assert "**S2** Add a map" in suggestions
    assert "ignore" in suggestions
    assert _record(text)["suggestions"] == 2 and sum(_record(text)["counts"].values()) == 1


@pytest.mark.asyncio
async def test_they_never_block(models, spec_file):  # noqa: F811
    models.add(SOL, answer(suggestions=[{**PUSH, "severity": "critical"}]))
    result, text = await _review(spec_file)
    assert result.verdict == "ready" and "Blocking" not in text
    assert "No flaws found" in text


@pytest.mark.asyncio
async def test_a_bad_one_does_not_cost_a_repair(models, spec_file):  # noqa: F811
    models.add(SOL, answer(finding(), suggestions=["Add a map", 7.5, {"location": "FR-001"}, PUSH]))
    result, _ = await _review(spec_file)
    assert len(models.requests) == 1
    assert [s.text for s in result.reviews[0].suggestions] == ["Add a map", "Push locations instead of polling"]


@pytest.mark.asyncio
@pytest.mark.parametrize("later, kept", [({}, 1), ({"suggestions": []}, 0), ({"suggestions": [PUSH, PUSH]}, 2)])
async def test_the_last_list_counts(models, spec, later, kept):  # noqa: F811
    models.add(SOL, answer(suggestions=[PUSH], lookups=[look()]), answer(**later))
    result, _ = await _review(spec)
    assert len(result.reviews[0].suggestions) == kept


@pytest.mark.asyncio
async def test_a_severity_filter_hides_them(models, spec_file):  # noqa: F811
    models.add(SOL, answer(finding(), suggestions=[PUSH]))
    _, text = await _review(spec_file, severity_filter="high")
    assert "Push locations" not in text and "1 suggestion not shown" in text


@pytest.mark.asyncio
async def test_the_reviewer_is_told_the_difference(models, spec_file):  # noqa: F811
    models.add(SOL, answer())
    await _review(spec_file)
    system = models.requests[0][1]
    assert "Owner decision:" in system
    assert "Never refer to another finding by its number" in system
    assert "WHAT COUNTS AS A FLAW" in system and '"suggestions"' in system and '"consequence"' in system
