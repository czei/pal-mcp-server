"""Pins today's code review, so that adding document reviews cannot change it by accident.

These passed before any of that work began. If one fails, code reviews have changed.
"""

import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from systemprompts import CODEREVIEW_PROMPT
from tools.codereview import CodeReviewTool

PROMPT_SHA256 = "77e68446a3cbac3aaeaf385ddffc253b9b0f7fbea8fee99bd9d7a9f5a44a9544"


def _arguments(files, **extra):
    return {
        "step": "Review the change",
        "step_number": 1,
        "total_steps": 1,
        "next_step_required": False,
        "findings": "Looks fine so far",
        "relevant_files": [str(f) for f in files],
        "model": "flash",
        **extra,
    }


async def _review(files, **extra):
    """Run a review against a fake model. Returns (response, what the model was sent)."""
    provider = Mock()
    provider.generate_content.return_value = Mock(content="[HIGH] code.py:1 - a problem")
    allocation = SimpleNamespace(file_tokens=50_000, total_tokens=200_000)
    context = Mock(provider=provider, capabilities=None, calculate_token_allocation=Mock(return_value=allocation))
    tool = CodeReviewTool()
    with patch.object(CodeReviewTool, "_resolve_model_context", return_value=("flash", context)):
        result = await tool.execute(_arguments(files, **extra))
    provider.generate_content.assert_called_once()
    return json.loads(result[0].text), provider.generate_content.call_args.kwargs


@pytest.fixture
def code_file(tmp_path):
    path = tmp_path / "code.py"
    path.write_text("def add(a, b):\n    return a - b\n")
    return path


def test_system_prompt_is_unchanged():
    assert hashlib.sha256(CODEREVIEW_PROMPT.encode()).hexdigest() == PROMPT_SHA256


@pytest.mark.asyncio
async def test_one_file_review(code_file):
    response, sent = await _review([code_file])

    assert CODEREVIEW_PROMPT in (sent["system_prompt"] or "") + sent["prompt"]
    for expected in ("=== CODE REVIEW REQUEST ===", "Review the change", "Looks fine so far", "return a - b"):
        assert expected in sent["prompt"]
    assert sent["model_name"] == "flash"
    assert sent["thinking_mode"] == "high"

    assert response["status"] == "calling_expert_analysis"
    assert response["code_review_status"]
    assert response["expert_analysis"]["raw_analysis"] == "[HIGH] code.py:1 - a problem"
    assert set(response) == {
        "code_review_complete",
        "code_review_status",
        "complete_code_review",
        "continuation_id",
        "expert_analysis",
        "file_context",
        "important_considerations",
        "metadata",
        "next_step_required",
        "next_steps",
        "status",
        "step_number",
        "total_steps",
    }


@pytest.mark.asyncio
async def test_spec_kit_document_beside_code_stays_a_code_review(code_file, tmp_path):
    spec = tmp_path / "spec.md"
    spec.write_text("# Feature Specification: Adding\n")

    response, sent = await _review([code_file, spec])

    assert response["status"] == "calling_expert_analysis"
    assert "=== CODE REVIEW REQUEST ===" in sent["prompt"]
    assert "return a - b" in sent["prompt"] and "Feature Specification: Adding" in sent["prompt"]
