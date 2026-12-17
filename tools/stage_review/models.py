"""Types for reviews of Spec Kit documents. See specs/002-speckit-stage-reviews/data-model.md."""

from dataclasses import dataclass, field
from typing import Literal, Optional

from tools.project_lookup.lookup import Lookup

Stage = Literal["spec", "plan", "tasks"]
Severity = Literal["critical", "high", "medium", "low"]
Verdict = Literal["ready", "needs_revision", "not_reviewed"]
Independence = Literal["independent", "same_family", "not_verified"]

SEVERITIES: tuple[Severity, ...] = ("critical", "high", "medium", "low")
BLOCKING_SEVERITIES: tuple[Severity, ...] = ("critical", "high")


@dataclass(frozen=True)
class FocusArea:
    """One kind of problem to look for at a stage."""

    id: str
    title: str
    looks_for: str


@dataclass(frozen=True)
class ExpectedReference:
    """Material a stage is normally checked against."""

    name: str
    file_names: tuple[str, ...]
    checks: str  # What cannot be checked without it
    in_document: Optional[str] = None  # Pattern showing the document already holds it


@dataclass(frozen=True)
class StageDefinition:
    stage: Stage
    title: str
    standard_name: str
    focus_areas: tuple[FocusArea, ...]
    expected_references: tuple[ExpectedReference, ...]
    out_of_scope: str  # What belongs to a later stage


PriorStatusName = Literal["resolved", "not_resolved", "unclear"]


@dataclass
class PriorFinding:
    """A finding from an earlier review, to be checked again."""

    id: str
    severity: str
    location: str
    problem: str


@dataclass
class PriorStatus:
    finding: PriorFinding
    status: PriorStatusName
    reason: str = ""


@dataclass
class StageReviewRequest:
    stage: Stage
    primary_document: str
    references: list[str] = field(default_factory=list)
    focus_note: Optional[str] = None
    named_model: Optional[str] = None  # Only when the user chose one
    author_family: str = "anthropic"
    severity_filter: str = "all"
    outside_review_allowed: bool = True
    prior_findings: list[PriorFinding] = field(default_factory=list)
    allow_lookups: bool = True  # Let the reviewer open other project files
    ignored_options: list[str] = field(default_factory=list)  # Sent, but without effect here


@dataclass
class MaterialFile:
    path: str
    name: str  # What the reviewer is told: the path without the folders above the project
    text: str  # With line numbers
    raw_text: str  # As written, for finding quotes
    tokens: int
    sha256: str  # Of the original bytes


@dataclass
class ReviewMaterial:
    primary: MaterialFile
    references: list[MaterialFile] = field(default_factory=list)
    omitted: list[tuple[str, str]] = field(default_factory=list)  # (path, reason)
    missing: list[ExpectedReference] = field(default_factory=list)

    @property
    def sha256(self) -> str:
        return self.primary.sha256

    @property
    def tokens(self) -> int:
        return self.primary.tokens + sum(reference.tokens for reference in self.references)


@dataclass
class Finding:
    id: str  # Given by the reviewer at first, then replaced by ours in the final order
    severity: Severity
    focus_area: str
    location: str
    problem: str
    consequence: str  # What goes wrong if the document is followed as it is. Without one, it is no flaw
    remedy: str
    quote: Optional[str] = None
    quote_found: Optional[bool] = None  # None when there is no quote to look for
    requirement_ids: list[str] = field(default_factory=list)
    coverage_gap: bool = False  # The document leaves out something an earlier one calls for
    first_round: int = 0  # 0 for the first answer, otherwise the round of lookups that led to it
    lowered_from: Optional[str] = None  # It blocked in an earlier answer, at this severity


@dataclass
class Suggestion:
    """Something the reviewer would do differently. It never affects the verdict."""

    text: str
    location: str = ""
    benefit: str = ""


@dataclass
class Review:
    """One reviewer's work."""

    model: str
    family: Optional[str]
    independence: Independence
    fallback: bool = False
    findings: list[Finding] = field(default_factory=list)
    first_findings: list[Finding] = field(default_factory=list)  # As they were before any lookup
    withdrawn: list[tuple[Finding, str]] = field(default_factory=list)  # With the reviewer's reason
    suggestions: list[Suggestion] = field(default_factory=list)
    prior_status: list[PriorStatus] = field(default_factory=list)  # One per earlier finding
    open_checks: list[str] = field(default_factory=list)  # Doubts it could not settle
    lookups: list[Lookup] = field(default_factory=list)
    files_opened: dict[str, list[str]] = field(default_factory=dict)  # Name to the reasons given
    files_matched: list[str] = field(default_factory=list)  # Seen only as matching lines of a search
    stopped_early: Optional[str] = None  # Why it ended before the reviewer was done
    error_type: Optional[str] = None  # Set if the review failed
    raw_answer: Optional[str] = None  # Only when the answer could not be read
    usage: dict[str, int] = field(default_factory=dict)  # Requests, and tokens in and out
    duration_ms: int = 0

    @property
    def usable(self) -> bool:
        return self.error_type is None


@dataclass
class StageReviewResult:
    definition: StageDefinition
    request: StageReviewRequest
    verdict: Verdict
    reason: Optional[str] = None  # Why there was no review
    lookups_off: Optional[str] = None  # Why the reviewer could not open other files
    material: Optional[ReviewMaterial] = None
    reviews: list[Review] = field(default_factory=list)

    @property
    def blocking(self) -> list[Finding]:
        return [f for review in self.reviews for f in review.findings if f.severity in BLOCKING_SEVERITIES]


class NotReviewable(Exception):
    """The document itself cannot be reviewed. The message is shown to the user."""
