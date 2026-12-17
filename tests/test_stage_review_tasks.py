"""Reviews of task lists."""

import pytest

from tests.stage_review_helpers import SPEC, answer, finding, models  # noqa: F401
from tools.stage_review.models import StageReviewRequest
from tools.stage_review.report import render_report
from tools.stage_review.reviewer import run_stage_review

SOL = "gpt-6.2-sol"


@pytest.fixture
def tasks(tmp_path):
    (tmp_path / "tasks.md").write_text("# Tasks: Parcels\n\n- [ ] T001 [P] Do it in app.py\n")
    (tmp_path / "plan.md").write_text("# Implementation Plan: Parcels\n")
    (tmp_path / "spec.md").write_text(SPEC)
    return tmp_path / "tasks.md"


async def _review(tasks, *references):
    request = StageReviewRequest(
        stage="tasks", primary_document=str(tasks), references=[str(tasks.parent / name) for name in references]
    )
    result = await run_stage_review(request)
    return result, render_report(result)


@pytest.mark.asyncio
async def test_prompt(models, tasks):  # noqa: F811
    models.add(SOL, answer())
    await _review(tasks, "spec.md", "plan.md")
    _, system, _ = models.requests[0]
    for expected in (
        "traceability",
        "decomposition",
        "ordering_parallelism",
        "coverage_gap",
        "requirement or plan commitment",
        "mandatory quality check",
        "same file",
        "depend on each other",
        "do not say which files",
        "suggested split",
    ):
        assert expected in system, expected


@pytest.mark.asyncio
async def test_runs_without_the_specification(models, tasks):  # noqa: F811
    models.add(SOL, answer())
    result, text = await _review(tasks, "plan.md")
    assert result.verdict == "ready"
    section = text.split("## Checks not performed")[1]
    assert "specification: not supplied" in section and "requirement" in section
    assert "plan: not supplied" not in section


@pytest.mark.asyncio
async def test_gaps_by_heading(models, tasks):  # noqa: F811
    item = finding(
        focus_area="traceability", quote=None, requirement_ids=[], location="Plan, Rollback", coverage_gap=True
    )
    models.add(SOL, answer(item))
    _, text = await _review(tasks, "spec.md", "plan.md")
    assert "Plan, Rollback" in text.split("## Coverage gaps")[1].split("## ")[0]
