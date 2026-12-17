"""Every model in a debate must be able to see the files in every round.

Workflow tools run Round 1 through their own expert analysis, then hand over to the
debate orchestrator. These tests check that the file contents survive that handover.
"""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

import config
from debate.orchestrator import DebateOrchestrator
from sessions.manager import SessionManager
from sessions.memory import build_context_for_model
from sessions.types import DebateConfig, ModelState
from tools.analyze import AnalyzeTool
from tools.codereview import CodeReviewTool
from tools.debug import DebugIssueTool
from tools.docgen import DocgenTool
from tools.precommit import PrecommitTool
from tools.refactor import RefactorTool
from tools.secaudit import SecauditTool
from tools.testgen import TestGenTool as GenerateTestsTool  # alias stops pytest collecting it
from tools.thinkdeep import ThinkDeepTool
from tools.tracer import TracerTool
from tools.workflow.workflow_mixin import BaseWorkflowMixin

FILE_MARKER = "def visible_in_every_round(): pass"
MODELS = ["model-a", "model-b", "model-c"]
SYNTHESIZER = "model-synth"


@pytest.fixture
def session_manager(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EVALUATION_LOG_DIR", str(tmp_path / "logs"))
    manager = SessionManager()
    yield manager
    manager.executor.shutdown(wait=False)


def _recording_provider_call():
    """Return (calls, fn), where calls collects (model_id, full text the model received)."""
    calls = []

    def call(messages, model_id):
        calls.append((model_id, "\n".join(m["content"] for m in messages)))
        return {"content": f"critique from {model_id}", "tokens": {"input": 1, "output": 1}}

    return calls, call


def _model_context(model_id):
    provider = Mock()
    provider.generate_content.return_value = Mock(content=f"round 1 findings from {model_id}")
    allocation = SimpleNamespace(file_tokens=50_000, total_tokens=200_000)
    return Mock(provider=provider, capabilities=None, calculate_token_allocation=Mock(return_value=allocation))


async def _run_debate(session_manager, source_file, debate_max_rounds=2, tool_class=CodeReviewTool):
    tool = tool_class()
    tool._session_manager = session_manager
    tool._model_context = _model_context("caller")  # set by execute_workflow in production
    tool.initial_request = "Review this file"
    tool._update_consolidated_findings(
        {
            "step": "Review",
            "step_number": 1,
            "findings": "None yet",
            "files_checked": [str(source_file)],
            "relevant_files": [str(source_file)],
            "relevant_context": [],
            "issues_found": [],
            "images": [],
            "confidence": "high",
            "hypothesis": "None yet",
        }
    )
    request = SimpleNamespace(
        debate_mode=True,
        debate_models=[{"alias": m, "model": m} for m in MODELS],
        debate_max_rounds=debate_max_rounds,
        synthesis_mode="synthesize",
        synthesis_model=SYNTHESIZER,
        temperature=None,
        thinking_mode=None,
    )
    calls, provider_call = _recording_provider_call()
    with (
        patch("utils.model_context.ModelContext", side_effect=_model_context),
        patch("debate.routing.build_provider_call_fn", return_value=provider_call),
        patch.object(tool, "get_validated_temperature", return_value=(0.3, [])),
    ):
        report = await tool._run_debate_via_expert_analysis({}, request)
    return report, calls


# planner is absent because it takes no files; consensus runs its own multi-model flow
@pytest.mark.parametrize(
    "tool_class",
    [
        AnalyzeTool,
        CodeReviewTool,
        DebugIssueTool,
        DocgenTool,
        GenerateTestsTool,
        PrecommitTool,
        RefactorTool,
        SecauditTool,
        ThinkDeepTool,
        TracerTool,
    ],
)
@pytest.mark.asyncio
async def test_round2_reviewers_and_synthesizer_see_the_code(tmp_path, session_manager, tool_class):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    report, calls = await _run_debate(session_manager, source_file, tool_class=tool_class)

    assert report is not None
    assert sorted(model for model, _ in calls) == sorted(MODELS + [SYNTHESIZER])
    for model, received in calls:
        assert FILE_MARKER in received, f"{model} did not receive the file"


@pytest.mark.asyncio
async def test_round2_does_not_repeat_the_code(tmp_path, session_manager):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    _, calls = await _run_debate(session_manager, source_file)

    for model, received in calls:
        assert received.count(FILE_MARKER) == 1, f"{model} received the file more than once"


@pytest.mark.asyncio
async def test_follow_ups_still_have_the_code(tmp_path, session_manager):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    await _run_debate(session_manager, source_file)

    (runtimes,) = session_manager._worker_runtimes.values()
    for alias in MODELS:
        history = "\n".join(m["content"] for m in runtimes[alias].messages)
        assert FILE_MARKER in history
        assert f"round 1 findings from {alias}" in history


@pytest.mark.asyncio
async def test_single_round_synthesis_sees_the_code(tmp_path, session_manager):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    _, calls = await _run_debate(session_manager, source_file, debate_max_rounds=1)

    assert [model for model, _ in calls] == [SYNTHESIZER]
    assert FILE_MARKER in calls[0][1]


@pytest.mark.asyncio
async def test_orchestrator_falls_back_to_user_prompt(session_manager):
    """Callers that do not supply Round 1 prompts keep the previous behavior."""
    calls, provider_call = _recording_provider_call()

    await DebateOrchestrator(session_manager).run_debate_from_round1_results(
        task_type="codereview",
        system_prompt="SYSTEM",
        user_prompt="REQUEST",
        round1_results={"a": "one", "b": "two"},
        round1_failures={},
        model_configs=[
            {"alias": a, "model": f"model-{a}", "provider_name": "test", "max_context": 200_000} for a in ("a", "b")
        ],
        debate_config=DebateConfig(synthesis_model=SYNTHESIZER),
        provider_call_fn=provider_call,
    )

    assert len(calls) == 3
    for model, received in calls:
        assert "REQUEST" in received
        if model != SYNTHESIZER:
            assert received.startswith("SYSTEM")


def test_single_model_thinkdeep_prompt_is_unchanged(tmp_path):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")
    tool = ThinkDeepTool()
    tool._model_context = _model_context("model-a")
    tool.consolidated_findings.relevant_files = [str(source_file)]
    request = SimpleNamespace(temperature=None, thinking_mode=None)

    with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
        single = tool._build_expert_analysis_call(request, tool._model_context)
        debate = tool._build_expert_analysis_call(request, tool._model_context, for_debate=True)

    assert FILE_MARKER not in single["prompt"]
    assert FILE_MARKER in debate["prompt"]


@pytest.mark.asyncio
async def test_synthesizer_sees_the_round1_version_of_the_code(tmp_path, session_manager):
    """Files may be edited while Round 1 is running."""
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")
    original = CodeReviewTool._run_expert_analysis_for_model

    async def edit_file_after_round1(self, *args, **kwargs):
        result = await original(self, *args, **kwargs)
        source_file.write_text("changed = True\n")
        return result

    with patch.object(CodeReviewTool, "_run_expert_analysis_for_model", edit_file_after_round1):
        _, calls = await _run_debate(session_manager, source_file, debate_max_rounds=1)

    assert FILE_MARKER in dict(calls)[SYNTHESIZER]


@pytest.mark.asyncio
async def test_report_says_when_the_synthesizer_could_not_see_the_code(tmp_path, session_manager):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    with patch.object(CodeReviewTool, "_build_synthesis_context", return_value=None):
        report, _ = await _run_debate(session_manager, source_file)

    assert "combined the reviews without seeing the files" in report


@pytest.mark.asyncio
async def test_models_do_not_debate_files_they_cannot_see(tmp_path, session_manager):
    source_file = tmp_path / "app.py"
    source_file.write_text(FILE_MARKER + "\n")

    with patch.object(CodeReviewTool, "_prepare_files_for_expert_analysis", return_value=""):
        report, calls = await _run_debate(session_manager, source_file)

    assert report is None
    assert calls == []


def test_synthesis_context_failure_does_not_stop_the_debate():
    tool = CodeReviewTool()
    tool._model_context = "original"

    with patch("utils.model_context.ModelContext", side_effect=ValueError("unknown model")):
        assert BaseWorkflowMixin._build_synthesis_context(tool, "missing") is None

    assert tool._model_context == "original"


def _long_history(exchanges):
    messages = [{"role": "system", "content": "SYSTEM"}]
    for i in range(exchanges):
        question = FILE_MARKER if i == 0 else f"question {i}"
        messages += [{"role": "user", "content": question}, {"role": "assistant", "content": f"answer {i}"}]
    return messages


def _state(summary=""):
    return ModelState(
        alias="a", provider_name="p", model_id="m", max_context=1000, compression_threshold=1, working_summary=summary
    )


@pytest.mark.parametrize("exchanges", [1, 2, 3, 4, 5, 6, 12, 30])
def test_compression_keeps_the_files(exchanges):
    messages = _long_history(exchanges)

    result = build_context_for_model(_state(), messages, "next question")

    contents = [m["content"] for m in result]
    assert contents.count(FILE_MARKER) == 1
    assert contents[0] == "SYSTEM"
    assert contents[-2:] == [f"answer {exchanges - 1}", "next question"]
    assert len(contents) == len(set(contents)), "an exchange was repeated"


def test_repeated_compression_does_not_pile_up_markers():
    messages = _long_history(30)
    for i in range(3):
        messages = build_context_for_model(_state("summary so far"), messages, f"follow-up {i}")
        messages.append({"role": "assistant", "content": f"reply {i}"})

    contents = [m["content"] for m in messages]
    assert contents.count(FILE_MARKER) == 1
    assert sum("[COMPRESSED SESSION CONTEXT" in c for c in contents) == 1
    assert sum(c.startswith("Understood. I have the compressed") for c in contents) == 1


def test_short_history_is_not_modified():
    messages = _long_history(1)

    result = build_context_for_model(_state(), messages, "next question")

    assert len(messages) == 3
    assert len(result) == 4
