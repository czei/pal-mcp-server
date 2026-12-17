"""Model comparisons must survive unknown token counts, and label their groups correctly."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import config
from evaluation.logger import EvaluationLogger
from evaluation.reporter import EvaluationReporter
from tools.compare_models import CompareModelsTool

RECORDS = [
    {"model": "a", "task_type": "codereview-spec", "input_tokens": 100, "output_tokens": 20, "latency_ms": 1000},
    {"model": "a", "task_type": "codereview-spec", "input_tokens": None, "output_tokens": None, "latency_ms": None},
    {"model": "a", "task_type": "codereview-plan", "input_tokens": 10, "output_tokens": 2, "latency_ms": 10},
    {"model": "b", "task_type": "codereview-tasks", "input_tokens": 10, "output_tokens": 2, "latency_ms": 10},
]


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    (tmp_path / "evaluation.jsonl").write_text("".join(json.dumps({**r, "status": "success"}) + "\n" for r in RECORDS))
    monkeypatch.setattr(config, "EVALUATION_LOG_DIR", str(tmp_path))
    return tmp_path


def _groups(log_dir, **query):
    result = EvaluationReporter(EvaluationLogger(str(log_dir))).query(**query)
    return {(c["model"], c["task_type"]): c for c in result["comparisons"]}


def test_unknown_values_are_left_out_of_averages(log_dir):
    group = _groups(log_dir, group_by="model_and_task_type")[("a", "codereview-spec")]
    assert group["query_count"] == 2
    assert group["total_tokens"] == 120
    assert group["avg_tokens_per_response"] == 120
    assert group["avg_latency_ms"] == 1000


def test_each_grouping_fills_the_right_field(log_dir):
    assert set(_groups(log_dir, group_by="model")) == {("a", None), ("b", None)}
    assert set(_groups(log_dir, group_by="task_type")) == {
        (None, "codereview-spec"),
        (None, "codereview-plan"),
        (None, "codereview-tasks"),
    }
    assert ("b", "codereview-tasks") in _groups(log_dir, group_by="model_and_task_type")


def test_a_colon_in_a_model_name_does_not_shift_the_fields(tmp_path):
    record = {"model": "claude-v1:0", "task_type": "codereview-spec", "status": "success"}
    (tmp_path / "evaluation.jsonl").write_text(json.dumps(record) + "\n")
    assert set(_groups(tmp_path, group_by="model_and_task_type")) == {("claude-v1:0", "codereview-spec")}


@pytest.mark.asyncio
async def test_the_tool_filters_by_stage(log_dir):
    result = await CompareModelsTool().execute({"task_type": "codereview-plan", "group_by": "model"})
    comparisons = json.loads(json.loads(result[0].text)["content"])["comparisons"]
    assert [(c["model"], c["query_count"]) for c in comparisons] == [("a", 1)]


@pytest.mark.parametrize("enabled", [True, False])
def test_the_tool_is_offered_with_debate_on_or_off(enabled):
    """Tools are registered on import, so this needs a fresh process."""
    code = (
        f"import config; config.DEBATE_FEATURE_ENABLED = {enabled}; import server; "
        "print('TOOLS', 'compare_models' in server.TOOLS, 'follow_up' in server.TOOLS)"
    )
    root = Path(__file__).resolve().parent.parent
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
    assert f"TOOLS True {enabled}" in out.stdout, out.stderr[-500:]
