"""Tests for the per-model expert analysis debate integration.

Validates that when debate_mode=true, each debate model runs the tool's
FULL expert analysis (with file embedding, system prompt augmentation,
temperature validation, etc.) rather than a generic flat prompt.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from providers.shared import ModelCapabilities, ProviderType, RangeTemperatureConstraint
from tests.mock_helpers import create_mock_provider

# ─── Helpers ────────────────────────────────────────────────────────────


class MockConsolidatedFindings:
    """Minimal ConsolidatedFindings stand-in for tests."""

    def __init__(self, **kwargs):
        self.relevant_files = kwargs.get("relevant_files", ["/src/app.py"])
        self.findings = kwargs.get("findings", ["Step 1: Found issue"])
        self.issues_found = kwargs.get("issues_found", [{"severity": "high", "description": "Bug found"}])
        self.files_checked = kwargs.get("files_checked", ["/src/app.py"])
        self.relevant_context = kwargs.get("relevant_context", ["App.run"])
        self.hypotheses = kwargs.get("hypotheses", [])
        self.images = kwargs.get("images", [])
        self.confidence = kwargs.get("confidence", "medium")


def _make_model_response(content: str):
    """Create a mock provider response."""
    resp = Mock()
    resp.content = content
    resp.usage = {"input_tokens": 100, "output_tokens": 200}
    resp.model_name = "test-model"
    resp.metadata = {"finish_reason": "STOP"}
    return resp


# ─── Tests: _build_expert_analysis_call ─────────────────────────────────


class TestBuildExpertAnalysisCall:
    """Tests that _build_expert_analysis_call runs all tool-specific hooks."""

    def _make_tool(self):
        """Create a minimal workflow tool instance with mocks."""
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes on startup"
        # Debug's prepare_expert_analysis_context calls _prepare_file_content_for_prompt
        # which requires _model_context to be set
        mock_ctx = Mock()
        mock_ctx.capabilities = Mock()
        mock_ctx.capabilities.context_window = 200000
        mock_ctx.capabilities.max_output_tokens = 8192
        tool._model_context = mock_ctx
        return tool

    def test_returns_all_required_keys(self):
        tool = self._make_tool()
        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = "high"

        with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        assert "prompt" in result
        assert "system_prompt" in result
        assert "temperature" in result
        assert "thinking_mode" in result
        assert "images" in result

    def test_includes_file_content_when_tool_requests_it(self):
        """Debug tool bakes files into prepare_expert_analysis_context.
        Other tools use should_include_files_in_expert_prompt + mixin file embedding."""
        from tools.codereview import CodeReviewTool

        tool = CodeReviewTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_request = "Review the code"
        tool.review_config = {}

        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = None

        # CodeReview returns True for should_include_files_in_expert_prompt
        assert tool.should_include_files_in_expert_prompt() is True

        with (
            patch.object(tool, "_prepare_files_for_expert_analysis", return_value="FILE CONTENT HERE"),
            patch.object(tool, "get_validated_temperature", return_value=(0.3, [])),
        ):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        assert "FILE CONTENT HERE" in result["prompt"]

    def test_embeds_system_prompt_when_tool_requests_it(self):
        from tools.codereview import CodeReviewTool

        tool = CodeReviewTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_request = "Review the code"
        tool.review_config = {}

        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = None

        # CodeReview embeds system prompt
        assert tool.should_embed_system_prompt() is True

        with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        # System prompt should be embedded in main prompt, cleared separately
        assert result["system_prompt"] == ""
        assert len(result["prompt"]) > 0

    def test_does_not_embed_system_prompt_for_debug(self):
        tool = self._make_tool()
        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = None

        # Debug does NOT embed system prompt
        assert tool.should_embed_system_prompt() is False

        with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        # System prompt should remain separate
        assert result["system_prompt"] != ""

    def test_includes_images_when_present(self):
        tool = self._make_tool()
        tool.consolidated_findings.images = ["/tmp/screenshot.png"]
        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = None

        with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        assert result["images"] == ["/tmp/screenshot.png"]

    def test_no_images_when_absent(self):
        tool = self._make_tool()
        tool.consolidated_findings.images = []
        mock_ctx = Mock()
        mock_ctx.capabilities = None
        mock_request = Mock()
        mock_request.temperature = 0.3
        mock_request.thinking_mode = None

        with patch.object(tool, "get_validated_temperature", return_value=(0.3, [])):
            result = tool._build_expert_analysis_call(mock_request, mock_ctx)

        assert result["images"] is None


# ─── Tests: _parse_expert_response ──────────────────────────────────────


class TestParseExpertResponse:

    def _make_tool(self):
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        return tool

    def test_parses_json_response(self):
        tool = self._make_tool()
        data = {"status": "analysis_complete", "root_cause": "null pointer"}
        resp = _make_model_response(json.dumps(data))

        result = tool._parse_expert_response(resp)
        assert result["status"] == "analysis_complete"
        assert result["root_cause"] == "null pointer"

    def test_parses_json_in_markdown_code_block(self):
        tool = self._make_tool()
        data = {"status": "ok"}
        resp = _make_model_response(f"```json\n{json.dumps(data)}\n```")

        result = tool._parse_expert_response(resp)
        assert result["status"] == "ok"

    def test_handles_plain_text_response(self):
        tool = self._make_tool()
        resp = _make_model_response("This is a plain text analysis of the bug.")

        result = tool._parse_expert_response(resp)
        assert result["format"] == "text"
        assert "plain text analysis" in result["raw_analysis"]

    def test_handles_empty_response(self):
        tool = self._make_tool()
        resp = Mock()
        resp.content = ""

        result = tool._parse_expert_response(resp)
        assert result["status"] == "empty_response"

    def test_handles_none_content(self):
        tool = self._make_tool()
        resp = Mock()
        resp.content = None

        result = tool._parse_expert_response(resp)
        assert result["status"] == "empty_response"


# ─── Tests: _call_expert_analysis unchanged behavior ────────────────────


class TestCallExpertAnalysisUnchanged:
    """Verifies the refactored _call_expert_analysis preserves its exact behavior."""

    @pytest.mark.asyncio
    async def test_single_model_path_calls_generate_content(self):
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider()
        mock_provider.generate_content.return_value = _make_model_response(
            json.dumps({"status": "analysis_complete", "root_cause": "segfault"})
        )

        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None
        tool._model_context = mock_ctx
        tool._current_model_name = "gemini-2.5-flash"

        result = await tool._call_expert_analysis({}, Mock(temperature=0.3, thinking_mode=None))

        assert result["status"] == "analysis_complete"
        assert result["root_cause"] == "segfault"
        mock_provider.generate_content.assert_called_once()

    @pytest.mark.asyncio
    async def test_single_model_path_handles_error(self):
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider()
        mock_provider.generate_content.side_effect = RuntimeError("API timeout")

        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None
        tool._model_context = mock_ctx
        tool._current_model_name = "gemini-2.5-flash"

        result = await tool._call_expert_analysis({}, Mock(temperature=0.3, thinking_mode=None))

        assert result["status"] == "analysis_error"
        assert "API timeout" in result["error"]


# ─── Tests: _run_expert_analysis_for_model ──────────────────────────────


class TestRunExpertAnalysisForModel:

    @pytest.mark.asyncio
    async def test_resolves_provider_for_model(self):
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider(model_name="gpt-5")
        mock_provider.generate_content.return_value = _make_model_response(
            json.dumps({"status": "analysis_complete", "finding": "race condition"})
        )

        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None

        with patch("utils.model_context.ModelContext", return_value=mock_ctx):
            result = await tool._run_expert_analysis_for_model(Mock(temperature=0.3, thinking_mode=None), "gpt-5")

        assert result["status"] == "analysis_complete"
        assert result["finding"] == "race condition"
        mock_provider.generate_content.assert_called_once()

    @pytest.mark.asyncio
    async def test_handles_provider_error(self):
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_ctx = Mock()
        mock_ctx.provider = Mock()
        mock_ctx.provider.generate_content.side_effect = RuntimeError("Model unavailable")
        mock_ctx.capabilities = None

        with patch("utils.model_context.ModelContext", return_value=mock_ctx):
            result = await tool._run_expert_analysis_for_model(
                Mock(temperature=0.3, thinking_mode=None), "broken-model"
            )

        assert result["status"] == "analysis_error"
        assert "Model unavailable" in result["error"]


# ─── Tests: _render_expert_result_as_text ───────────────────────────────


class TestRenderExpertResultAsText:

    def _render(self, result):
        from tools.workflow.workflow_mixin import BaseWorkflowMixin

        return BaseWorkflowMixin._render_expert_result_as_text(result)

    def test_renders_plain_text_response(self):
        result = {"format": "text", "raw_analysis": "The bug is in line 42.", "status": "analysis_complete"}
        text = self._render(result)
        assert text == "The bug is in line 42."

    def test_renders_structured_json(self):
        result = {"root_cause": "null pointer", "severity": "high", "files": ["/src/app.py", "/src/util.py"]}
        text = self._render(result)
        assert "root_cause" in text
        assert "null pointer" in text
        assert "/src/app.py" in text

    def test_renders_error(self):
        result = {"status": "analysis_error", "error": "timeout"}
        text = self._render(result)
        assert "timeout" in text

    def test_handles_empty_result(self):
        text = self._render({})
        # Empty dict has no status field, so treated as error with "unknown"
        assert "unknown" in text.lower() or text == "{}"

    def test_handles_none(self):
        text = self._render(None)
        assert "error" in text.lower()


# ─── Tests: handle_work_completion debate path ──────────────────────────


class TestHandleWorkCompletionDebatePath:
    """Tests that debate_mode=true triggers the new per-model path,
    and debate_mode=false preserves the exact original behavior."""

    @pytest.mark.asyncio
    async def test_debate_mode_false_takes_normal_path(self):
        """When debate_mode is false, _run_debate_via_expert_analysis is never called."""
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider()
        mock_provider.generate_content.return_value = _make_model_response(json.dumps({"status": "analysis_complete"}))
        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None
        tool._model_context = mock_ctx
        tool._current_model_name = "gemini-2.5-flash"

        response_data = {}
        request = Mock(temperature=0.3, thinking_mode=None)
        arguments = {"debate_mode": False}

        with patch.object(tool, "_run_debate_via_expert_analysis") as mock_debate:
            result = await tool.handle_work_completion(response_data, request, arguments)

        mock_debate.assert_not_called()
        assert "_debate_direct_response" not in result

    @pytest.mark.asyncio
    async def test_debate_mode_true_triggers_debate_path(self):
        """When debate_mode=true + DEBATE_FEATURE_ENABLED, the new debate method is called."""
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        arguments = {"debate_mode": True}
        request = Mock(temperature=0.3, thinking_mode=None)

        with (
            patch("config.DEBATE_FEATURE_ENABLED", True),
            patch.object(
                tool, "_run_debate_via_expert_analysis", new_callable=AsyncMock, return_value="## Debate Result\nTest"
            ) as mock_debate,
        ):
            result = await tool.handle_work_completion({}, request, arguments)

        mock_debate.assert_called_once()
        assert "_debate_direct_response" in result
        assert "Debate Result" in result["_debate_direct_response"]

    @pytest.mark.asyncio
    async def test_debate_mode_true_but_feature_disabled_takes_normal_path(self):
        """When DEBATE_FEATURE_ENABLED=false, debate_mode is ignored."""
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider()
        mock_provider.generate_content.return_value = _make_model_response(json.dumps({"status": "analysis_complete"}))
        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None
        tool._model_context = mock_ctx
        tool._current_model_name = "gemini-2.5-flash"

        arguments = {"debate_mode": True}
        request = Mock(temperature=0.3, thinking_mode=None)

        with (
            patch("config.DEBATE_FEATURE_ENABLED", False),
            patch.object(tool, "_run_debate_via_expert_analysis") as mock_debate,
        ):
            result = await tool.handle_work_completion({}, request, arguments)

        mock_debate.assert_not_called()
        assert "_debate_direct_response" not in result

    @pytest.mark.asyncio
    async def test_debate_fallback_to_normal_when_debate_returns_none(self):
        """If _run_debate_via_expert_analysis returns None (e.g. no models),
        falls through to the normal expert analysis path."""
        from tools.debug import DebugIssueTool as DebugTool

        tool = DebugTool()
        tool.consolidated_findings = MockConsolidatedFindings()
        tool.initial_issue = "App crashes"

        mock_provider = create_mock_provider()
        mock_provider.generate_content.return_value = _make_model_response(json.dumps({"status": "analysis_complete"}))
        mock_ctx = Mock()
        mock_ctx.provider = mock_provider
        mock_ctx.capabilities = None
        tool._model_context = mock_ctx
        tool._current_model_name = "gemini-2.5-flash"

        arguments = {"debate_mode": True}
        request = Mock(temperature=0.3, thinking_mode=None)

        with (
            patch("config.DEBATE_FEATURE_ENABLED", True),
            patch.object(tool, "_run_debate_via_expert_analysis", new_callable=AsyncMock, return_value=None),
        ):
            result = await tool.handle_work_completion({}, request, arguments)

        # Should have fallen through to normal expert analysis
        assert "_debate_direct_response" not in result
        assert "expert_analysis" in result


# ─── Tests: format_debate_result ────────────────────────────────────────


class TestFormatDebateResult:

    def test_formats_basic_debate_result(self):
        from debate.routing import format_debate_result
        from sessions.types import DebateConfig
        from tools.models import ModelDebateResponse, SynthesisResult

        debate_result = Mock()
        debate_result.responses = [
            ModelDebateResponse(
                alias="analyst_0",
                model="gpt-5",
                provider="openai",
                round1_content="GPT analysis here",
                round2_content="GPT critique here",
                latency_ms=1500,
                tokens={"input": 100, "output": 200},
                status="success",
            ),
            ModelDebateResponse(
                alias="analyst_1",
                model="gemini-pro",
                provider="google",
                round1_content="Gemini analysis here",
                round2_content="Gemini critique here",
                latency_ms=1200,
                tokens={"input": 80, "output": 180},
                status="success",
            ),
        ]
        debate_result.synthesis = SynthesisResult(
            mode="synthesize",
            synthesis="Both models agree the bug is a race condition.",
            agreement_points=["Race condition in thread pool"],
            disagreement_points=[],
            recommendations=["Add mutex lock"],
            synthesizer_model="claude-opus",
        )
        debate_result.warnings = []
        debate_result.participation = "2/2"
        debate_result.round2_participation = "2/2"
        debate_result.timing = {"round1_ms": 1500, "round2_ms": 1200, "synthesis_ms": 800}
        debate_result.session_id = "test-session-123"
        debate_result.trace_id = "test-trace-456"
        debate_result.context_requests = []

        config = DebateConfig(max_round=2, synthesis_mode="synthesize", enable_context_requests=False)
        model_configs = [
            {"alias": "analyst_0", "model": "gpt-5"},
            {"alias": "analyst_1", "model": "gemini-pro"},
        ]

        markdown = format_debate_result(debate_result, config, model_configs, "debug")

        assert "Debate Result" in markdown
        assert "Config C" in markdown  # 2-round, no context requests = Config C
        assert "GPT analysis here" in markdown
        assert "Gemini analysis here" in markdown
        assert "race condition" in markdown
        assert "Add mutex lock" in markdown
