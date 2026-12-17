"""What callers are told about reviewing Spec Kit documents."""

import re
from pathlib import Path

import pytest

from server import build_client_instructions
from tools.codereview import CodeReviewTool

SKILL = Path(__file__).resolve().parent.parent / "integrations" / "speckit-pal-review" / "SKILL.md"


@pytest.mark.parametrize("auto_mode", [True, False])
@pytest.mark.parametrize("debate_enabled", [True, False])
def test_callers_are_told_how_to_review_a_document(auto_mode, debate_enabled):
    instructions = build_client_instructions(auto_mode, debate_enabled)

    assert "`review_target`" in instructions and "`primary_document`" in instructions
    assert "Do not use `planner` as a review" in instructions
    assert ("debate_preset" in instructions) == debate_enabled


def test_the_gate_skill_uses_parameters_that_exist():
    """It tells an outdated server by a missing `review_target`, so a renamed parameter would stop every gate."""
    parameters = CodeReviewTool().get_input_schema()["properties"]
    text = SKILL.read_text()
    step = text[text.index("## Step 2") : text.index("## Step 3")]
    named = set(re.findall(r"^- `(\w+)`|, `(\w+)`:", step, flags=re.MULTILINE))
    named = {name for pair in named for name in pair if name}

    assert {"review_target", "relevant_files", "model", "step"} <= named
    assert named | {"primary_document", "prior_findings", "review_type"} <= set(parameters)
