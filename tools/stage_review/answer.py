"""Reads a reviewer's answer, and follows its findings from one answer to the next."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Any, Optional, get_args

from tools.project_lookup.lookup import Lookup, one_line, parse_lookups
from tools.stage_review.models import (
    BLOCKING_SEVERITIES,
    SEVERITIES,
    Finding,
    PriorStatusName,
    ReviewMaterial,
    StageDefinition,
    Suggestion,
)

# The field of each kind of lookup that says what to look for


class AnswerFormatError(Exception):
    """The reviewer's answer is not in the required format."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Answer:
    findings: list[Finding]
    withdrawn: dict[str, str] = field(default_factory=dict)  # The reviewer's id to its reason
    lookups: list[Lookup] = field(default_factory=list)
    open_checks: list[str] = field(default_factory=list)
    prior: dict[str, tuple[PriorStatusName, str]] = field(default_factory=dict)  # Id to status and reason
    suggestions: Optional[list[Suggestion]] = None  # None if the answer has no such list


def parse_answer(text: str, stage: StageDefinition, lookups_allowed: bool = False) -> Answer:
    """Read a reviewer's answer.

    Raises:
        AnswerFormatError: With every problem found, for use in a repair request.
    """
    start, end = (text or "").find("{"), (text or "").rfind("}")
    if start < 0 or end < start or (text.lstrip().startswith("[")):
        raise AnswerFormatError(["The answer is not a JSON object."])
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as error:
        raise AnswerFormatError([f"The answer is not valid JSON: {error.msg} at line {error.lineno}."]) from None
    except ValueError:
        raise AnswerFormatError(["The answer is not valid JSON: it holds a number that is too long."]) from None
    except RecursionError:
        raise AnswerFormatError(["The answer is not valid JSON: it is nested too deeply."]) from None

    items = data.get("findings")
    if not isinstance(items, list):
        raise AnswerFormatError(['"findings" must be a list.'])

    problems: list[str] = []
    answer = Answer([_parse_finding(item, number, stage, problems) for number, item in enumerate(items, 1)])
    _parse_prior(data.get("prior_findings"), answer, problems)
    answer.suggestions = _parse_suggestions(data.get("suggestions"))
    answer.open_checks = [text for check in _list(data, "open_checks", problems) if (text := one_line(check))]
    if lookups_allowed:
        _parse_lookup_fields(data, answer, problems)
    if problems:
        raise AnswerFormatError(problems)
    return answer


def _parse_finding(item: Any, number: int, stage: StageDefinition, problems: list[str]) -> Optional[Finding]:
    where = f"Finding {number}"
    if not isinstance(item, dict):
        problems.append(f"{where} must be an object.")
        return None

    before = len(problems)
    texts = {}
    for name in ("severity", "focus_area", "location", "problem", "consequence", "remedy"):
        value = item.get(name)
        if not isinstance(value, str) or not value.strip():
            problems.append(f'{where}: "{name}" must be text.')
        else:
            texts[name] = " ".join(value.split())  # One line, so that it cannot imitate a part of the report

    area_ids = [area.id for area in stage.focus_areas]
    for name, allowed in (("severity", list(SEVERITIES)), ("focus_area", area_ids)):
        if name in texts:
            texts[name] = texts[name].lower()
            if texts[name] not in allowed:
                problems.append(f'{where}: "{name}" is "{texts[name]}", but must be one of {", ".join(allowed)}.')

    quote = item.get("quote")
    if quote is not None and not isinstance(quote, str):
        problems.append(f'{where}: "quote" must be text or null.')
    ids = item.get("requirement_ids")
    ids = [] if ids is None else ids
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        problems.append(f'{where}: "requirement_ids" must be a list of text.')

    if len(problems) > before:
        return None
    return Finding(
        id=one_line(item.get("id")),
        quote=(quote or "").strip() or None,
        requirement_ids=[one_line(i) for i in ids if one_line(i)],
        coverage_gap=item.get("coverage_gap") is True,
        **texts,
    )


def _parse_suggestions(items: Any) -> Optional[list[Suggestion]]:
    """Read what can be read. Suggestions are optional, so a bad one is not worth another request."""
    if not isinstance(items, list):
        return None
    items = [item if isinstance(item, dict) else {"suggestion": item} for item in items]
    return [
        Suggestion(text, one_line(item.get("location")), one_line(item.get("benefit")))
        for item in items
        if (text := one_line(item.get("suggestion")))
    ]


def _parse_prior(items: Any, answer: Answer, problems: list[str]) -> None:
    if items is None:
        return
    allowed = get_args(PriorStatusName)
    for item in items if isinstance(items, list) else [None]:
        if not isinstance(item, dict) or not one_line(item.get("id")) or item.get("status") not in allowed:
            problems.append(f'Each item in "prior_findings" needs an "id" and a "status" of {", ".join(allowed)}.')
        else:
            answer.prior[one_line(item["id"])] = (item["status"], one_line(item.get("reason")))


def _list(data: dict, name: str, problems: list[str]) -> list:
    value = data.get(name)
    if value is not None and not isinstance(value, list):
        problems.append(f'"{name}" must be a list.')
    return value if isinstance(value, list) else []


def _parse_lookup_fields(data: dict, answer: Answer, problems: list[str]) -> None:
    answer.lookups = parse_lookups(_list(data, "lookups", problems), problems)

    for item in _list(data, "withdrawn", problems):
        if not isinstance(item, dict) or not one_line(item.get("id")) or not one_line(item.get("reason")):
            problems.append('Each item in "withdrawn" needs an "id" and a "reason".')
        else:
            answer.withdrawn[one_line(item["id"])] = one_line(item["reason"])

    # Without ids, findings could not be followed into the next answer
    if answer.lookups:
        ids = [finding.id for finding in answer.findings if finding]
        if not all(ids) or len(set(ids)) < len(ids):
            problems.append('Every finding needs its own "id" when you ask for lookups.')


class FindingTracker:
    """Keeps every finding a reviewer makes, until it withdraws it with a reason."""

    def __init__(self, first: Answer):
        self._findings = dict(self._keyed(first, 0))
        self._withdrawn: dict[str, tuple[Finding, str]] = {}
        self.first_findings = [replace(finding) for finding in first.findings]

    def update(self, answer: Answer, round_number: int) -> None:
        """Take in the answer to a round of lookups. A finding it simply leaves out stays."""
        for key, finding in self._keyed(answer, round_number):
            known = self._findings.get(key) or self._withdrawn.pop(key, (None,))[0]
            finding.first_round = known.first_round if known else round_number
            if known and finding.severity not in BLOCKING_SEVERITIES:
                blocking_before = known.severity if known.severity in BLOCKING_SEVERITIES else None
                finding.lowered_from = blocking_before or known.lowered_from
            self._findings[key] = finding

        still_made = {finding.id for finding in answer.findings}
        for key, reason in answer.withdrawn.items():
            if key in self._findings and key not in still_made:
                self._withdrawn[key] = (self._findings.pop(key), reason)

    @staticmethod
    def _keyed(answer: Answer, round_number: int) -> Iterator[tuple[str, Finding]]:
        """Each finding with a key of its own. A repeated or missing id must not replace another finding."""
        seen = set()
        for number, finding in enumerate(answer.findings):
            key = finding.id
            if not key or key in seen:
                key = f"\0{round_number}.{number}"  # No id from a reviewer can contain this
            seen.add(key)
            yield key, finding

    @property
    def findings(self) -> list[Finding]:
        return list(self._findings.values())

    @property
    def withdrawn(self) -> list[tuple[Finding, str]]:
        return list(self._withdrawn.values())


def finish_findings(findings: list[Finding], material: ReviewMaterial, opened_texts: list[str]) -> list[Finding]:
    """Check quotes, sort by severity and then document order, and number the findings."""
    others = [reference.raw_text for reference in material.references] + opened_texts
    texts = [_squash(material.primary.raw_text), *map(_squash, others)]
    positions = {}
    for index, finding in enumerate(findings):
        position = None
        if finding.quote:
            quote = _squash(finding.quote)
            finding.quote_found = bool(quote) and any(quote in text for text in texts)
            position = texts[0].find(quote) if quote in texts[0] else None
        positions[id(finding)] = (position if position is not None else len(texts[0]), index)

    ordered = sorted(findings, key=lambda f: (SEVERITIES.index(f.severity), positions[id(f)]))
    for number, finding in enumerate(ordered, 1):
        finding.id = f"F{number}"
    return ordered


# Models often swap one form of these for another
_LOOKALIKES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "*": None, "`": None})


def _squash(text: str) -> str:
    """Ignore case, line breaks, Markdown emphasis and the style of quotes and dashes in a quote."""
    return " ".join(text.translate(_LOOKALIKES).split()).casefold()
