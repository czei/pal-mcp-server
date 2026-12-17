"""What is recorded about a review, and what never is (FR-027)."""

import json
import logging

import pytest

from tests.stage_review_helpers import answer, finding, models, read_log, spec_file  # noqa: F401
from tools.stage_review.models import StageReviewRequest
from tools.stage_review.reviewer import run_stage_review

SOL, NEON = "gpt-6.2-sol", "gemini-4-neon"
PRIVATE = ["MUST NOT be shown", "FR-001 and FR-002", "Decide which one"]


async def _review(spec_file):  # noqa: F811
    return await run_stage_review(StageReviewRequest(stage="spec", primary_document=str(spec_file)))


@pytest.mark.asyncio
async def test_one_line_per_request(models, spec_file, tmp_path):  # noqa: F811
    models.add(SOL, "broken", answer(finding()))
    result = await _review(spec_file)

    first, repair = read_log(tmp_path)
    assert [first["attempt"], repair["attempt"]] == ["first", "repair"]
    assert first["trace_id"] == repair["trace_id"]
    assert (first["status"], first["error_type"]) == ("error", "malformed_answer")
    assert "verdict" not in first

    expected = {
        "event": "stage_review",
        "model": SOL,
        "provider": "openai",
        "task_type": "codereview-spec",
        "stage": "spec",
        "status": "success",
        "error_type": None,
        "input_tokens": 100,
        "output_tokens": 10,
        "document_sha256": result.material.sha256,
        "verdict": "needs_revision",
    }
    assert {key: repair[key] for key in expected} == expected
    assert repair["counts"]["severity"]["high"] == 1
    assert repair["counts"]["focus_area"] == {"consistency": 1}
    assert repair["latency_ms"] >= 0


@pytest.mark.asyncio
@pytest.mark.parametrize("usage", [None, {}, {"input_tokens": 0, "output_tokens": 0}])
async def test_unknown_usage_is_null(models, spec_file, tmp_path, usage):  # noqa: F811
    models.usage = usage
    models.add(SOL, answer())
    await _review(spec_file)
    (event,) = read_log(tmp_path)
    assert event["input_tokens"] is None and event["output_tokens"] is None


@pytest.mark.asyncio
async def test_failures_complete_the_record(models, spec_file, tmp_path):  # noqa: F811
    models.add(SOL, RuntimeError("down")).add(NEON, RuntimeError("down"))
    await _review(spec_file)
    events = read_log(tmp_path)
    assert [e["attempt"] for e in events] == ["first", "fallback"]
    assert events[-1]["verdict"] == "not_reviewed"


@pytest.mark.asyncio
async def test_a_log_that_cannot_be_written_does_not_lose_the_review(models, spec_file, tmp_path):  # noqa: F811
    (tmp_path / "evaluation-logs").write_text("a file where the folder should be")
    models.add(SOL, answer(finding()))
    assert (await _review(spec_file)).verdict == "needs_revision"


@pytest.mark.asyncio
async def test_private_text_is_never_logged(models, spec_file, tmp_path, caplog):  # noqa: F811
    with caplog.at_level(logging.DEBUG):
        models.add(SOL, RuntimeError(f"Bad request: {spec_file.read_text()}")).add(NEON, answer(finding()))
        await _review(spec_file)
        models.add(SOL, "broken " + PRIVATE[0], "broken " + PRIVATE[0])
        await _review(spec_file)

    events = json.dumps(read_log(tmp_path))
    for text in PRIVATE:
        assert text not in caplog.text
        assert text not in events
    assert "spec.md" not in events and "Requirements" not in events
