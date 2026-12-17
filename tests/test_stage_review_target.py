"""What is under review: code, a Spec Kit document, or unclear. Rules from the tool contract."""

import pytest

from tools.stage_review.stages import STAGES, resolve_target

SPEC, PLAN, TASKS = "/p/specs/1/spec.md", "/p/specs/1/plan.md", "/p/specs/1/tasks.md"
CODE = "/p/app.py"


def _resolve(**kwargs):
    target = resolve_target(**kwargs)
    return target.kind, target.stage, target.document


@pytest.mark.parametrize(
    "request_fields, expected",
    [
        # 0. A code review that is being continued stays one
        ({"continued_tool": "codereview", "relevant_files": [SPEC]}, ("code", None, None)),
        ({"continued_tool": "codereview", "review_target": "spec", "primary_document": SPEC}, ("code", None, None)),
        ({"continued_tool": "analyze", "relevant_files": [SPEC]}, ("stage", "spec", SPEC)),
        # 1. Stated by the caller
        ({"review_target": "code", "relevant_files": [SPEC]}, ("code", None, None)),
        ({"review_target": "plan", "primary_document": "/p/design.md"}, ("stage", "plan", "/p/design.md")),
        ({"review_target": "tasks", "relevant_files": [SPEC, PLAN, TASKS]}, ("stage", "tasks", TASKS)),
        # 2. The primary document has a standard name
        ({"primary_document": PLAN, "relevant_files": [SPEC, CODE]}, ("stage", "plan", PLAN)),
        # 3. One file with a standard name
        ({"relevant_files": [TASKS]}, ("stage", "tasks", TASKS)),
        # 5. Everything else is code
        ({"relevant_files": [CODE]}, ("code", None, None)),
        ({"relevant_files": [SPEC, CODE]}, ("code", None, None)),
        ({"relevant_files": ["/p/README.md"]}, ("code", None, None)),
        ({"relevant_files": ["/p/research.md", "/p/data-model.md"]}, ("code", None, None)),
        ({}, ("code", None, None)),
    ],
)
def test_target(request_fields, expected):
    assert _resolve(**request_fields) == expected


@pytest.mark.parametrize(
    "request_fields",
    [
        {"relevant_files": [SPEC, PLAN]},  # 4. Several documents, none named as the one under review
        {"relevant_files": [SPEC, "/p/specs/1/research.md"]},
        {"primary_document": "/p/design.md"},  # Unusual name, no target
        {"review_target": "spec"},  # No document
        {"review_target": "spec", "relevant_files": [PLAN]},
        {"review_target": "spec", "relevant_files": [SPEC, "/p/specs/2/spec.md"]},
    ],
)
def test_unclear_requests_get_a_question(request_fields):
    target = resolve_target(**request_fields)
    assert target.kind == "question"
    assert "primary_document" in target.question or "review_target" in target.question


def test_every_stage_has_three_focus_areas():
    for stage in STAGES.values():
        assert len(stage.focus_areas) == 3
