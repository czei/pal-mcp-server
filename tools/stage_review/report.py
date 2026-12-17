"""The verdict, the report and the log of a stage review."""

import json
import logging
import re
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import PurePath
from typing import Any, Optional

from evaluation.logger import EvaluationLogger
from tools.project_lookup.lookup import Lookup
from tools.stage_review.models import (
    BLOCKING_SEVERITIES,
    SEVERITIES,
    Finding,
    Review,
    ReviewMaterial,
    StageDefinition,
    StageReviewResult,
    Verdict,
)

logger = logging.getLogger(__name__)

_VERDICTS = {
    "ready": "READY for the next stage",
    "needs_revision": "NEEDS REVISION",
    "not_reviewed": "NOT REVIEWED",
}

FAILURES = {
    "timeout": "did not answer in time",
    "rate_limited": "could not be called because the rate limit was reached",
    "provider_unavailable": "is failing repeatedly and was not called",
    "provider_error": "returned an error",
    "request_too_long": "cannot take a request this long",
    "lookup_failed": "could not be answered, as a lookup failed",
    "malformed_answer": "did not answer in a readable format",
}


def decide_verdict(reviews: list[Review]) -> tuple[Verdict, Optional[str]]:
    """Apply the fixed rule to the findings. The reviewer's own opinion plays no part."""
    usable = [review for review in reviews if review.usable]
    if not usable:
        return "not_reviewed", " ".join(f"{r.model} {FAILURES[r.error_type]}." for r in reviews)
    blocked = any(f.severity in BLOCKING_SEVERITIES for review in usable for f in review.findings)
    return ("needs_revision" if blocked else "ready"), None


def render_report(result: StageReviewResult) -> str:
    """Markdown for the user. Empty sections are left out."""
    sections = [_verdict_section(result)]
    for review in result.reviews:
        if review.usable:
            sections.append(_findings_section(result, review))
            sections.append(_withdrawn_section(review))
            sections.append(_gaps_section(review))
            sections.append(_suggestions_section(result, review))
        elif review.raw_answer:
            sections.append(_raw_answer_section(review))
    if result.verdict != "not_reviewed":
        sections.append(_unperformed_section(result))
        sections += [_files_section(review) for review in result.reviews if review.usable]
        sections += [_prior_section(review) for review in result.reviews if review.usable]
    if result.material:
        sections.append(_record_section(result))
    return "\n\n".join(section for section in sections if section)


def _verdict_section(result: StageReviewResult) -> str:
    lines = [f"# {_VERDICTS[result.verdict]}: {PurePath(result.request.primary_document).name}", ""]
    if result.reason:
        lines += [result.reason, ""]

    for review in result.reviews:
        if review.usable:
            lines.append(f"Reviewed by {review.model}{_independence(review)}.")
            if review.stopped_early:
                lines.append(f"The review **stopped early** because {review.stopped_early}. Its findings so far stand.")
    if result.lookups_off and result.verdict != "not_reviewed":
        lines.append(f"The reviewer could not open other project files: {result.lookups_off}.")
    if result.request.ignored_options:
        names = ", ".join(result.request.ignored_options)
        lines.append(f"These options have no effect on document reviews and were ignored: {names}.")

    for review in result.reviews:
        if remaining := [entry.finding.id for entry in review.prior_status if entry.status == "not_resolved"]:
            noun = "earlier finding is" if len(remaining) == 1 else "earlier findings are"
            lines.append(f"{len(remaining)} {noun} not resolved: {', '.join(remaining)}.")

    if result.blocking:
        lines += ["", "Blocking:"]
        lines += [f"- **{f.id}** ({f.severity}) {_first_sentence(f.problem)}" for f in result.blocking]
    if result.verdict != "not_reviewed" and any(review.findings for review in result.reviews):
        lines += [
            "",
            "Check each flaw against the document before acting on it, then fix it or say why not. "
            "Reviewers are sometimes wrong.",
        ]
    return "\n".join(lines).strip()


def _first_sentence(text: str) -> str:
    """Enough to see what a finding is about. The full text follows under Flaws."""
    return re.split(r"(?<=[.!?])\s+(?=[A-Z\"'`(])", " ".join(text.split()), maxsplit=1)[0]


def _independence(review: Review) -> str:
    notes = []
    if review.fallback:
        notes.append("a fallback, because the preferred reviewer was unavailable")
    if review.independence == "same_family":
        notes.append("**not independent**: it comes from the same company as the author")
    elif review.independence == "not_verified":
        notes.append("**not independent** as far as is known: the company behind this model is unknown")
    return f" ({'; '.join(notes)})" if notes else ""


def _findings_section(result: StageReviewResult, review: Review) -> str:
    titles = {area.id: area.title for area in result.definition.focus_areas}
    lines = ["## Flaws", ""]
    if not review.findings:
        return "\n".join([*lines, f"No flaws found. Checked: {', '.join(titles.values())}."])

    lowest = result.request.severity_filter
    shown = [f for f in review.findings if lowest == "all" or SEVERITIES.index(f.severity) <= SEVERITIES.index(lowest)]
    for finding in shown:
        lines += [_finding(finding, titles), ""]
    if hidden := len(review.findings) - len(shown):
        lines.append(f"{hidden} finding{'s' if hidden > 1 else ''} below {lowest} severity not shown.")
    return "\n".join(lines).strip()


def _finding(finding: Finding, titles: dict[str, str]) -> str:
    lines = [
        f"### {finding.id}. {finding.severity.capitalize()}: {titles[finding.focus_area]}",
        "",
        f"- **Where**: {finding.location}"
        + (f" ({', '.join(finding.requirement_ids)})" if finding.requirement_ids else ""),
    ]
    if finding.quote:
        warning = "" if finding.quote_found else " (**quote not found** in the material, so check this one with care)"
        lines.append(f"- **Quote**: \"{' '.join(finding.quote.split())}\"{warning}")
    if finding.lowered_from:
        lines.append(f"- **Severity**: the reviewer lowered it from {finding.lowered_from} after opening files")
    lines += [
        f"- **Problem**: {finding.problem}",
        f"- **If left as it is**: {finding.consequence}",
        f"- **Remedy**: {finding.remedy}",
    ]
    return "\n".join(lines)


def _withdrawn_section(review: Review) -> str:
    if not review.withdrawn:
        return ""
    lines = [f"- {' '.join(f.problem.split())} **Withdrawn because**: {reason}" for f, reason in review.withdrawn]
    return "## Withdrawn findings\n\n" + "\n".join(lines)


def _gaps_section(review: Review) -> str:
    """What the document leaves out, by requirement identifier, or by heading where there is none."""
    gaps: dict[str, list[str]] = {}
    for finding in review.findings:
        if finding.coverage_gap:
            for name in finding.requirement_ids or [finding.location]:
                gaps.setdefault(name, []).append(finding.id)
    lines = [f"- {name} ({', '.join(ids)})" for name, ids in sorted(gaps.items())]
    return "## Coverage gaps\n\n" + "\n".join(lines) if lines else ""


def _suggestions_section(result: StageReviewResult, review: Review) -> str:
    count = len(review.suggestions)
    if not count:
        return ""
    if result.request.severity_filter != "all":
        return f"{count} suggestion{'s' if count > 1 else ''} not shown."
    lines = [
        f"- **S{number}** {f'({s.location}) ' if s.location else ''}{s.text}"
        + (f" **Benefit**: {s.benefit}" if s.benefit else "")
        for number, s in enumerate(review.suggestions, 1)
    ]
    intro = "These are not flaws. You can ignore any of them without giving a reason, and none affects the verdict."
    return f"## Suggestions\n\n{intro}\n\n" + "\n".join(lines)


def _files_section(review: Review) -> str:
    lines = [f"- {name}: {'; '.join(dict.fromkeys(why))}" for name, why in sorted(review.files_opened.items())]
    if only_matched := [name for name in review.files_matched if name not in review.files_opened]:
        lines.append(f"- Matching lines only, from searches: {', '.join(only_matched)}")
    refused = [f"- {entry.target}: {entry.why}" for entry in review.lookups if entry.outcome == "refused"]
    if refused:
        lines += ["", "Refused:", "", *refused]
    return "## Files the reviewer opened\n\n" + "\n".join(lines).strip() if lines else ""


def _prior_section(review: Review) -> str:
    if not review.prior_status:
        return ""
    lines = [
        f"- {entry.finding.id}, **{entry.status.replace('_', ' ')}**: {_first_sentence(entry.finding.problem)}"
        + (f" ({entry.reason})" if entry.reason else "")
        for entry in review.prior_status
    ]
    return "## Earlier findings\n\n" + "\n".join(lines)


def _unperformed_section(result: StageReviewResult) -> str:
    material = result.material
    lines = [f"- {m.name}: not supplied, so not checked: {m.checks}" for m in material.missing]
    for path, reason in material.omitted:
        name = PurePath(path).name
        checks = [e.checks for e in result.definition.expected_references if name in e.file_names]
        lines.append(f"- {name}: {reason}" + (f", so not checked: {checks[0]}" if checks else ""))
    for review in result.reviews:
        done = {_scope(entry) for entry in review.lookups if entry.outcome == "ok"}
        skipped = [entry for entry in review.lookups if entry.outcome == "over_limit"]
        lines += [
            f"- Not looked at, because of the limits on lookups: {_scope(entry)} ({entry.why})"
            for entry in skipped
            if _scope(entry) not in done
        ]
    doubts = [f"- {check}" for review in result.reviews for check in review.open_checks]
    sections = ["## Checks not performed\n\n" + "\n".join(lines)] if lines else []
    if doubts:
        intro = (
            "The reviewer suspected these but could not settle them. Any of them may be a flaw, so check them yourself."
        )
        sections.append(f"## Doubts to check\n\n{intro}\n\n" + "\n".join(doubts))
    return "\n\n".join(sections)


def _scope(lookup: Lookup) -> str:
    """What a lookup covers. Two reads of one file are not the same if they are of different lines."""
    where = f" in {lookup.path}" if lookup.path else f", lines {lookup.lines}" if lookup.lines else ""
    return f"{lookup.target}{where}"


def _raw_answer_section(review: Review) -> str:
    longest = max((len(run) for run in re.findall(r"`+", review.raw_answer)), default=0)
    fence = "`" * max(3, longest + 1)
    return (
        f"## What {review.model} answered\n\n"
        f"This could not be read as a review. It is not a verdict.\n\n{fence}\n{review.raw_answer}\n{fence}"
    )


def _record_section(result: StageReviewResult) -> str:
    counts = Counter(f.severity for review in result.reviews for f in review.findings)
    record = {
        "stage": result.definition.stage,
        "date": date.today().isoformat(),
        "document": PurePath(result.request.primary_document).name,
        "document_sha256": result.material.sha256,
        "references": {reference.name: reference.sha256 for reference in result.material.references},
        "verdict": result.verdict,
        "reviewers": [review.model for review in result.reviews if review.usable],
        "files_opened": sorted({name for review in result.reviews for name in review.files_opened}),
        "stopped_early": any(review.stopped_early for review in result.reviews),
        "counts": {severity: counts[severity] for severity in SEVERITIES},
        "suggestions": sum(len(review.suggestions) for review in result.reviews),
    }
    return f"## Review record\n\n```json\n{json.dumps(record, indent=2)}\n```"


class ReviewLog:
    """Collects one event per request, and writes them when the review ends.

    Figures only, so that it stays easy to query. The server log has the conversation.
    """

    def __init__(self, stage: StageDefinition, material: ReviewMaterial):
        trace_id = str(uuid.uuid4())
        self._common = {
            "event": "stage_review",
            "session_id": trace_id,
            "trace_id": trace_id,
            "task_type": f"codereview-{stage.stage}",
            "stage": stage.stage,
            "document_sha256": material.sha256,
        }
        self._events: list[dict[str, Any]] = []

    def add(
        self,
        *,
        attempt: str,
        model: str,
        provider: str,
        usage: Optional[dict],
        latency_ms: int,
        error_type: Optional[str],
        round_number: int = 0,
        lookups: Sequence[Lookup] = (),
    ) -> None:
        """Record one request. `lookups` are the ones whose results it carried."""
        usage = usage or {}
        self._events.append(
            {
                **self._common,
                "attempt": attempt,
                "round": round_number,
                "lookups": dict(Counter(lookup.outcome for lookup in lookups)),
                "lookup_tokens": sum(lookup.tokens for lookup in lookups),
                "model": model,
                "provider": provider,
                "status": "error" if error_type else "success",
                "error_type": error_type,
                # Providers that report nothing give 0, which is not a real count
                "input_tokens": usage.get("input_tokens") or None,
                "output_tokens": usage.get("output_tokens") or None,
                "latency_ms": latency_ms,
            }
        )

    def usage(self) -> dict[str, int]:
        """Requests made so far, and the tokens the provider reported."""
        tokens = {name: sum(event[name] or 0 for event in self._events) for name in ("input_tokens", "output_tokens")}
        return {"requests": len(self._events), **tokens}

    def mark_malformed(self) -> None:
        """The last request succeeded, but its answer could not be read."""
        self._events[-1].update(status="error", error_type="malformed_answer")

    async def write(self, result: StageReviewResult) -> None:
        if not self._events:
            return
        findings = [f for review in result.reviews for f in review.findings]
        self._events[-1].update(
            verdict=result.verdict,
            counts={
                "severity": {s: sum(f.severity == s for f in findings) for s in SEVERITIES},
                "focus_area": dict(Counter(f.focus_area for f in findings)),
                "first_round": dict(Counter(str(f.first_round) for f in findings)),
                "suggestions": sum(len(review.suggestions) for review in result.reviews),
            },
        )
        try:
            evaluation_logger = EvaluationLogger()
            for event in self._events:
                await evaluation_logger.log_event(event)
        except Exception as error:
            # A finished review is worth more than its log line
            logger.error("Could not log a stage review: %s", error)
