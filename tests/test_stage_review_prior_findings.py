"""Reviewing again after a revision: what became of the earlier findings (FR-024)."""

import pytest

import server
from tests.stage_review_helpers import answer, finding, models, spec_file  # noqa: F401
from tests.test_stage_review_lookups import look, spec  # noqa: F401
from tools.shared.exceptions import ToolExecutionError
from tools.stage_review.models import PriorFinding, StageReviewRequest
from tools.stage_review.report import render_report
from tools.stage_review.reviewer import run_stage_review

SOL = "gpt-6.2-sol"
PRIOR = [
    PriorFinding("F1", "high", "Requirements", "FR-001 and FR-002 contradict"),
    PriorFinding("F2", "high", "SC-001", "Tracking feels fast cannot be measured"),
    PriorFinding("F3", "low", "Title", "Unclear title"),
]


def status(identifier, value, reason="because"):
    return {"id": identifier, "status": value, "reason": reason}


async def _review(document, prior=PRIOR):
    result = await run_stage_review(StageReviewRequest("spec", str(document), prior_findings=list(prior)))
    return result, render_report(result)


@pytest.mark.asyncio
async def test_each_one_gets_a_status(models, spec_file):  # noqa: F811
    models.add(SOL, answer(prior_findings=[status("F1", "resolved", "FR-002 is gone"), status("F2", "not_resolved")]))
    result, text = await _review(spec_file)

    _, system, prompt = models.requests[0]
    assert "FR-001 and FR-002 contradict" in prompt and "prior_findings" in system
    assert [(s.finding.id, s.status) for s in result.reviews[0].prior_status] == [
        ("F1", "resolved"),
        ("F2", "not_resolved"),
        ("F3", "unclear"),  # Left out by the reviewer
    ]
    section = text.split("## Earlier findings")[1].split("## ")[0]
    assert "resolved" in section.lower() and "FR-002 is gone" in section and "Unclear title" in section


@pytest.mark.asyncio
async def test_they_do_not_decide_the_verdict(models, spec_file):  # noqa: F811
    models.add(SOL, answer(prior_findings=[status("F1", "not_resolved")]))
    result, text = await _review(spec_file)
    assert result.verdict == "ready"  # Only what the reviewer raises again as a finding counts
    assert "earlier finding" in text.split("## Findings")[0] and "F1" in text.split("## Findings")[0]


@pytest.mark.asyncio
async def test_without_earlier_findings_nothing_is_asked(models, spec_file):  # noqa: F811
    models.add(SOL, answer())
    _, text = await _review(spec_file, prior=[])
    assert "prior_findings" not in models.requests[0][1]
    assert "Earlier findings" not in text


@pytest.mark.asyncio
async def test_the_last_answer_counts(models, spec):  # noqa: F811
    models.add(
        SOL,
        answer(finding(id="1"), prior_findings=[status("F1", "unclear"), status("F2", "resolved")], lookups=[look()]),
        answer(finding(id="1"), prior_findings=[status("F1", "resolved")]),
    )
    result, _ = await _review(spec)
    assert [s.status for s in result.reviews[0].prior_status] == ["resolved", "resolved", "unclear"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["fixed", [{"id": "F1", "status": "fixed"}], [{"status": "resolved"}]])
async def test_malformed_statuses_are_repaired(models, spec_file, bad):  # noqa: F811
    models.add(SOL, answer(prior_findings=bad), answer(prior_findings=[status("F1", "resolved")]))
    result, _ = await _review(spec_file)
    assert len(models.requests) == 2
    assert result.reviews[0].prior_status[0].status == "resolved"


async def _call(path, prior):
    call = {"step": "x", "step_number": 1, "total_steps": 1, "next_step_required": False, "findings": "x"}
    call.update(model=SOL, primary_document=str(path), prior_findings=prior)
    return (await server.handle_call_tool("codereview", call))[0].text


@pytest.mark.asyncio
async def test_through_the_tool(models, spec_file):  # noqa: F811
    models.add(SOL, answer(prior_findings=[status("F1", "resolved")]))
    prior = [{"id": "F1", "severity": "high", "location": "Requirements", "problem": "They contradict"}]
    assert "## Earlier findings" in await _call(spec_file, prior)
    with pytest.raises(ToolExecutionError, match="problem"):
        await _call(spec_file, [{"id": "F1"}])
