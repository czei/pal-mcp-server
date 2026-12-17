"""The Spec Kit stages that can be reviewed, and how to tell what a request wants reviewed."""

from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal, Optional

from tools.stage_review.models import ExpectedReference, FocusArea, Stage, StageDefinition

STAGES: dict[str, StageDefinition] = {
    "spec": StageDefinition(
        stage="spec",
        title="specification",
        standard_name="spec.md",
        focus_areas=(
            FocusArea(
                "completeness",
                "Completeness and ambiguity",
                "missing requirements, undefined terms, unwritten error and edge behavior, clarification markers "
                "such as [NEEDS CLARIFICATION: ...] and leftover template text",
            ),
            FocusArea(
                "consistency",
                "Consistency and feasibility",
                "requirements that contradict each other, cannot coexist, or quietly grow the scope beyond what was "
                "asked for",
            ),
            FocusArea(
                "testability",
                "Testability",
                "requirements that cannot be verified, and acceptance or success criteria that cannot be measured",
            ),
        ),
        expected_references=(
            ExpectedReference(
                "original feature request",
                ("feature-request.md", "request.md"),
                "whether the specification covers what was asked for, and adds nothing else",
                in_document=r"(?m)^\*\*Input\*\*:[ \t]*(?!.*\$ARGUMENTS)\S",
            ),
            ExpectedReference(
                "constitution", ("constitution.md",), "whether the specification respects the project's own rules"
            ),
        ),
        out_of_scope="code, technology choices, architecture, file structure, task breakdown and effort estimates",
    ),
    "plan": StageDefinition(
        stage="plan",
        title="implementation plan",
        standard_name="plan.md",
        focus_areas=(
            FocusArea(
                "architecture_fit",
                "Architecture fit",
                "requirements the design does not deliver, rules of the constitution it breaks, contradictions between "
                "the plan and its design documents, and claims about existing code that the code does not bear out",
            ),
            FocusArea(
                "risk_sequencing",
                "Risk and sequencing",
                "steps placed before something they depend on, migration hazards, missing rollback paths, and risks "
                "with no answer",
            ),
            FocusArea(
                "security_data",
                "Security and data",
                "gaps in authentication boundaries, data flow, the handling of secrets, and anything that touches "
                "user data",
            ),
        ),
        expected_references=(
            ExpectedReference("specification", ("spec.md",), "whether the plan delivers every requirement"),
            ExpectedReference(
                "constitution", ("constitution.md",), "whether the plan respects the project's own rules"
            ),
        ),
        out_of_scope="individual tasks, finished code and line-by-line implementation detail",
    ),
    "tasks": StageDefinition(
        stage="tasks",
        title="task list",
        standard_name="tasks.md",
        focus_areas=(
            FocusArea(
                "traceability",
                "Traceability",
                "a requirement or plan commitment with no task, and tasks that trace to no requirement, plan "
                "commitment or mandatory quality check",
            ),
            FocusArea(
                "decomposition",
                "Decomposition quality",
                "tasks too large or too vague to complete without further design, or that cannot be done without the "
                "whole codebase in view",
            ),
            FocusArea(
                "ordering_parallelism",
                "Ordering and parallelism",
                "tasks placed before something they depend on, and tasks marked parallel that cannot safely be",
            ),
        ),
        expected_references=(
            ExpectedReference("specification", ("spec.md",), "whether every requirement has a task"),
            ExpectedReference("plan", ("plan.md",), "whether every commitment in the plan has a task"),
        ),
        out_of_scope="finished code and implementation detail a competent developer would settle while doing the task",
    ),
}

STANDARD_NAMES = {"spec.md": "spec", "plan.md": "plan", "tasks.md": "tasks"}

_SUPPORTING_NAMES = {"research.md", "data-model.md", "quickstart.md", "constitution.md"}
_SUPPORTING_FOLDERS = {"contracts", "checklists"}


@dataclass(frozen=True)
class Target:
    """What a request wants reviewed."""

    kind: Literal["code", "stage", "question"]
    stage: Optional[Stage] = None
    document: Optional[str] = None
    question: Optional[str] = None


CODE = Target("code")


def resolve_target(
    review_target: Optional[str] = None,
    primary_document: Optional[str] = None,
    relevant_files: Optional[list[str]] = None,
    continued_tool: Optional[str] = None,
) -> Target:
    """Decide what is under review. The order of these rules is part of the tool contract."""
    files = list(relevant_files or [])

    if continued_tool == "codereview" or review_target == "code":
        return CODE

    if review_target:
        if primary_document:
            return Target("stage", review_target, primary_document)
        matches = [f for f in files if STANDARD_NAMES.get(PurePath(f).name) == review_target]
        if len(matches) == 1:
            return Target("stage", review_target, matches[0])
        return _question(f"Which file is the {review_target} to review? Send its path as `primary_document`.", files)

    if primary_document:
        stage = STANDARD_NAMES.get(PurePath(primary_document).name)
        if stage:
            return Target("stage", stage, primary_document)
        return _question(
            f"What kind of document is {primary_document}? Send `review_target` as spec, plan, tasks or code.", []
        )

    stages = [STANDARD_NAMES[PurePath(f).name] for f in files if PurePath(f).name in STANDARD_NAMES]
    if stages and len(files) == 1:
        return Target("stage", stages[0], files[0])
    if stages and all(_is_spec_kit_document(f) for f in files):
        return _question(
            "Which of these documents should be reviewed? Send its path as `primary_document`; the others are used "
            "as reference material.",
            files,
        )
    return CODE


def _is_spec_kit_document(path: str) -> bool:
    parts = PurePath(path)
    return (
        parts.name in STANDARD_NAMES
        or parts.name in _SUPPORTING_NAMES
        or (parts.suffix == ".md" and bool(_SUPPORTING_FOLDERS.intersection(parts.parent.parts)))
    )


def _question(text: str, files: list[str]) -> Target:
    choices = "".join(f"\n- {f}" for f in files)
    return Target("question", question=text + choices)
