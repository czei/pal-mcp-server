"""Separate pieces of work must not share files or findings.

Tool instances live as long as the server, so state left over from one review would
otherwise reach the models in the next.
"""

import pytest

from tools.analyze import AnalyzeTool
from tools.codereview import CodeReviewTool
from tools.debug import DebugIssueTool
from tools.refactor import RefactorTool
from tools.secaudit import SecauditTool
from tools.thinkdeep import ThinkDeepTool

TOOLS = [AnalyzeTool, CodeReviewTool, DebugIssueTool, RefactorTool, SecauditTool, ThinkDeepTool]


def _arguments(source_file, note, step_number=1, **extra):
    return {
        "step": note,
        "step_number": step_number,
        "total_steps": 2,
        "next_step_required": True,
        "findings": note,
        "files_checked": [str(source_file)],
        "relevant_files": [str(source_file)],
        "model": "flash",
        **extra,
    }


@pytest.fixture
def files(tmp_path):
    first, second = tmp_path / "first.py", tmp_path / "second.py"
    first.write_text("a = 1\n")
    second.write_text("b = 2\n")
    return first, second


@pytest.mark.parametrize("tool_class", TOOLS)
@pytest.mark.asyncio
async def test_new_work_starts_clean(files, tool_class):
    first, second = files
    tool = tool_class()

    await tool.execute(_arguments(first, "first review"))
    await tool.execute(_arguments(second, "second review"))

    assert set(tool.consolidated_findings.relevant_files) == {str(second)}
    assert set(tool.consolidated_findings.files_checked) == {str(second)}
    assert not any("first review" in finding for finding in tool.consolidated_findings.findings)
    assert len(tool.work_history) == 1


@pytest.mark.parametrize("tool_class", TOOLS)
@pytest.mark.asyncio
async def test_later_steps_keep_earlier_ones(files, tool_class):
    first, second = files
    tool = tool_class()

    await tool.execute(_arguments(first, "step one"))
    await tool.execute(_arguments(second, "step two", step_number=2))

    assert set(tool.consolidated_findings.relevant_files) == {str(first), str(second)}
    assert len(tool.work_history) == 2
