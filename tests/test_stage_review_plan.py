"""Reviews of plans."""

import pytest

from tests.stage_review_helpers import SPEC, answer, finding, models  # noqa: F401
from tools.stage_review.models import StageReviewRequest
from tools.stage_review.report import render_report
from tools.stage_review.reviewer import run_stage_review

SOL = "gpt-6.2-sol"


@pytest.fixture
def plan(tmp_path):
    (tmp_path / "plan.md").write_text("# Implementation Plan: Parcels\n\nstore() encrypts parcels.\n")
    (tmp_path / "spec.md").write_text(SPEC)
    (tmp_path / "constitution.md").write_text("# Constitution\n\nAlways encrypt.\n")
    (tmp_path / "data-model.md").write_text("# Data Model\n\nParcel has a colour.\n")
    (tmp_path / "store.py").write_text("def store(p): pass\n")
    return tmp_path / "plan.md"


async def _review(plan, *references):
    request = StageReviewRequest(
        stage="plan", primary_document=str(plan), references=[str(plan.parent / name) for name in references]
    )
    result = await run_stage_review(request)
    return result, render_report(result)


def gap(**extra):
    return finding(focus_area="architecture_fit", quote=None, coverage_gap=True, **extra)


@pytest.mark.asyncio
async def test_prompt(models, plan):  # noqa: F811
    models.add(SOL, answer())
    await _review(plan, "spec.md", "constitution.md", "data-model.md", "store.py")
    _, system, prompt = models.requests[0]
    for expected in (
        "architecture_fit",
        "risk_sequencing",
        "security_data",
        "constitution",
        "coverage_gap",
        "existing code",
    ):
        assert expected in system
    assert "testability" not in system  # The specification's areas
    for name in ("spec.md", "constitution.md", "data-model.md", "store.py"):
        assert f"{name} ===" in prompt
    assert "MATERIAL YOU DO NOT HAVE" not in prompt


@pytest.mark.asyncio
async def test_missing_references_are_named_with_their_checks(models, plan):  # noqa: F811
    models.add(SOL, answer())
    _, text = await _review(plan)
    section = text.split("## Checks not performed")[1]
    assert "specification: not supplied" in section and "every requirement" in section
    assert "constitution: not supplied" in section
    assert "source" not in section and "design documents" not in section  # Not every plan has them


@pytest.mark.asyncio
async def test_coverage_gaps_by_identifier(models, plan):  # noqa: F811
    models.add(SOL, answer(gap(requirement_ids=["FR-002", "SC-001"]), gap(requirement_ids=["FR-001"])))
    result, text = await _review(plan, "spec.md")
    section = text.split("## Coverage gaps")[1].split("## ")[0]
    assert section.index("FR-001") < section.index("FR-002") < section.index("SC-001")
    assert "(F1)" in section and "(F2)" in section
    assert result.verdict == "needs_revision"


@pytest.mark.asyncio
async def test_coverage_gaps_by_heading(models, plan):  # noqa: F811
    """A specification without identifiers (FR-020)."""
    models.add(SOL, answer(gap(requirement_ids=[], location="Returns and refunds")))
    _, text = await _review(plan, "spec.md")
    assert "Returns and refunds" in text.split("## Coverage gaps")[1].split("## ")[0]


@pytest.mark.asyncio
async def test_other_findings_are_not_gaps(models, plan):  # noqa: F811
    models.add(SOL, answer(finding(focus_area="risk_sequencing")))
    _, text = await _review(plan, "spec.md")
    assert "## Coverage gaps" not in text


@pytest.mark.asyncio
async def test_a_claim_that_could_not_be_checked(models, plan):  # noqa: F811
    from tests.test_project_lookup_access import git

    git(plan.parent, "init", "-q")
    models.add(SOL, answer(open_checks=["Whether store() encrypts, as the plan says"]))
    _, text = await _review(plan, "spec.md")
    assert "Whether store() encrypts" in text.split("## Checks not performed")[1]
