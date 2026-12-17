"""Document reviews through the server's own entry point."""

import json

import pytest

import config
import server
from providers.registry import ModelProviderRegistry
from tests.stage_review_helpers import answer, finding, models, spec_file  # noqa: F401
from tools.shared.exceptions import ToolExecutionError
from tools.stage_review.stages import STAGES

SOL, NEON, OTHER = "gpt-6.2-sol", "gemini-4-neon", "gemini-2.5-flash"


@pytest.fixture(autouse=True)
def ordinary_default(models, monkeypatch):  # noqa: F811
    """The model the server would choose for other work. Reviews must not end up with it."""
    models.add(OTHER, answer())
    monkeypatch.setattr(ModelProviderRegistry, "get_preferred_fallback_model", lambda category=None: OTHER)
    monkeypatch.setattr(server, "DEFAULT_MODEL", "auto")


async def _call(**arguments):
    base = {"step": "NOTE-TO-SELF", "step_number": 1, "total_steps": 1, "next_step_required": False}
    result = await server.handle_call_tool("codereview", {**base, "findings": "MY-OWN-OPINION", **arguments})
    return result[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("default", ["auto", OTHER])
@pytest.mark.parametrize("model", [{}, {"model": "auto"}, {"model": ""}])
async def test_without_a_named_model_the_configured_reviewer_is_used(
    models, spec_file, monkeypatch, default, model  # noqa: F811
):
    monkeypatch.setattr(server, "DEFAULT_MODEL", default)
    models.add(SOL, answer(finding()))
    text = await _call(relevant_files=[str(spec_file)], **model)
    assert models.models_called == [SOL]
    assert text.startswith("# NEEDS REVISION")


@pytest.mark.asyncio
async def test_a_named_model_is_used(models, spec_file):  # noqa: F811
    models.add(SOL, answer()).add(NEON, answer())
    # A caller cannot pass its choice off as automatic
    await _call(relevant_files=[str(spec_file)], model=NEON, _model_was_auto=True)
    assert models.models_called == [NEON]


@pytest.mark.asyncio
async def test_primary_document_alone_is_enough(models, spec_file):  # noqa: F811
    models.add(SOL, answer())
    assert (await _call(primary_document=str(spec_file))).startswith("# READY")


@pytest.mark.asyncio
async def test_the_callers_views_are_not_sent(models, spec_file):  # noqa: F811
    models.add(SOL, answer())
    await _call(relevant_files=[str(spec_file)], issues_found=[{"severity": "high", "description": "MY-OWN-ISSUE"}])
    _, system, prompt = models.requests[0]
    for text in ("NOTE-TO-SELF", "MY-OWN-OPINION", "MY-OWN-ISSUE"):
        assert text not in system + prompt


@pytest.mark.asyncio
async def test_earlier_conversation_is_not_sent(models, spec_file):  # noqa: F811
    from utils.conversation_memory import add_turn, create_thread

    thread = create_thread("analyze", {"prompt": "EARLIER-CHAT", "model": OTHER})
    add_turn(thread, "assistant", "EARLIER-ANSWER", tool_name="analyze", model_name=OTHER)
    models.add(SOL, answer())

    text = await _call(relevant_files=[str(spec_file)], continuation_id=thread)

    assert text.startswith("# READY")
    assert models.models_called == [SOL]
    assert "EARLIER" not in "".join(models.requests[0][1:])


@pytest.mark.asyncio
@pytest.mark.parametrize("opt_out", [{"review_validation_type": "internal"}, {"use_assistant_model": False}])
async def test_opting_out(models, spec_file, opt_out):  # noqa: F811
    models.add(SOL, answer())
    text = await _call(relevant_files=[str(spec_file)], **opt_out)
    assert text.startswith("# NOT REVIEWED") and models.requests == []


@pytest.mark.asyncio
async def test_no_outside_model_available(models, spec_file):  # noqa: F811
    text = await _call(relevant_files=[str(spec_file)])
    assert text.startswith("# NOT REVIEWED") and models.requests == []


@pytest.mark.asyncio
async def test_unclear_requests_ask(models, spec_file):  # noqa: F811
    plan = spec_file.parent / "plan.md"
    plan.write_text("# Implementation Plan: Parcels\n")
    text = await _call(relevant_files=[str(spec_file), str(plan)])
    assert "primary_document" in text and models.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments", [{"primary_document": "spec.md"}, {"author_family": "acme"}, {"relevant_files_folder": True}]
)
async def test_bad_requests_are_errors(models, spec_file, arguments):  # noqa: F811
    models.add(SOL, answer())
    files = [str(spec_file)]
    if arguments.pop("relevant_files_folder", None):
        files.append(str(spec_file.parent))
        arguments = {"primary_document": str(spec_file)}
    with pytest.raises(ToolExecutionError) as error:
        await _call(relevant_files=files, **arguments)
    assert json.loads(error.value.payload)["status"] == "error"
    assert models.requests == []


@pytest.mark.asyncio
async def test_debate_options_are_ignored_and_mentioned(models, spec_file):  # noqa: F811
    models.add(SOL, answer())
    text = await _call(relevant_files=[str(spec_file)], debate_mode=True, debate_preset="quick")
    assert models.models_called == [SOL]
    assert "debate_mode" in text


@pytest.mark.asyncio
async def test_code_is_still_reviewed_as_code(models, spec_file, monkeypatch):  # noqa: F811
    code = spec_file.parent / "app.py"
    code.write_text("x = 1\n")
    text = await _call(relevant_files=[str(code), str(spec_file)], next_step_required=True, total_steps=2)
    assert json.loads(text)["status"] == "pause_for_code_review"


@pytest.mark.asyncio
async def test_code_review_still_needs_files(models):  # noqa: F811
    with pytest.raises(ToolExecutionError, match="relevant_files"):
        await _call(review_target="code", primary_document="/tmp/spec.md")


@pytest.mark.asyncio
async def test_stages_without_a_review_yet(models, spec_file, monkeypatch):  # noqa: F811
    """A lone plan.md used to get a code review, and must until plan reviews exist."""
    monkeypatch.delitem(STAGES, "plan", raising=False)
    models.add(SOL, answer())
    plan = spec_file.parent / "plan.md"
    plan.write_text("# Implementation Plan: Parcels\n")

    text = await _call(relevant_files=[str(plan)], next_step_required=True, total_steps=2)
    assert json.loads(text)["status"] == "pause_for_code_review"

    with pytest.raises(ToolExecutionError, match="plan"):
        await _call(relevant_files=[str(plan)], review_target="plan")
    assert models.requests == []


def test_the_schema_offers_the_new_options():
    properties = server.TOOLS["codereview"].get_input_schema()["properties"]
    assert properties["review_target"]["enum"] == ["code", *STAGES]
    assert {"primary_document", "author_family"} <= set(properties)
    assert config.STAGE_REVIEW_MODELS
