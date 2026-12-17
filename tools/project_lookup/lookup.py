"""Finds, searches and reads project files for a reviewer, within limits.

The reply format is set out in specs/002-speckit-stage-reviews/contracts/reviewer-messages.md.
"""

import re
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Any, Literal, Optional

from tools.project_lookup.access import ProjectAccess
from utils.token_utils import estimate_tokens

KINDS = ("find", "search", "read")
_TARGETS = {"find": "pattern", "search": "text", "read": "path"}

MAX_MATCHES = 100
MAX_NAMES = 300
MAX_LINE_LENGTH = 200

# Less than this is not worth another round
MIN_USEFUL_TOKENS = 200

# Share of the context window a whole request may fill. The rest is for the answer.
REQUEST_SHARE = 0.85

# Room for the markers and instructions around the results of a round of lookups
ROUND_OVERHEAD_TOKENS = 500

# Between excerpts from different places, so that no quote can match across two of them
EXCERPT_BREAK = "\n\x00\n"

# A refusal and a missing file read the same, so a refusal does not reveal that a file exists
NOT_AVAILABLE = "This file is not available."

Outcome = Literal["ok", "refused", "not_found", "over_limit"]


@dataclass
class Limits:
    rounds: int
    per_round: int
    tokens: int
    deadline: float  # On the time.monotonic() clock


@dataclass
class Lookup:
    """One request by the reviewer, and what came of it."""

    kind: str  # One of KINDS
    target: str  # A pattern, text or path
    why: str
    path: Optional[str] = None  # Where to search
    lines: Optional[str] = None  # Which lines to read, such as "10-20"
    round: int = 0
    outcome: Optional[Outcome] = None
    tokens: int = 0


def parse_lookups(items: list, problems: list[str]) -> list[Lookup]:
    """Read the lookups a reviewer asks for. What cannot be read is added to `problems`."""
    lookups = []
    for number, item in enumerate(items, 1):
        where = f"Lookup {number}"
        if not isinstance(item, dict):
            problems.append(f"{where} must be an object.")
            continue
        kind = item.get("kind")
        if kind not in KINDS:
            problems.append(f'{where}: "kind" is "{kind}", but must be one of {", ".join(KINDS)}.')
            continue
        before = len(problems)
        target, why = item.get(_TARGETS[kind]), one_line(item.get("why"))
        # Spaces inside are kept, as a search is for the exact text
        target = " ".join(target.splitlines()).strip() if isinstance(target, str) else ""
        if not target:
            problems.append(f'{where}: "{_TARGETS[kind]}" must be text.')
        if not why:
            problems.append(f'{where}: "why" must be text.')
        where_to_search = one_line(item.get("path")) if kind == "search" else ""
        if kind == "search" and item.get("path") is not None and not isinstance(item["path"], str):
            problems.append(f'{where}: "path" must be text.')
        if len(problems) == before:
            lines = None if item.get("lines") is None else one_line(str(item["lines"])) or None
            lookups.append(Lookup(kind, target, why, path=where_to_search or None, lines=lines))
    return lookups


def one_line(value: Any) -> str:
    """A value as one line of text. Models sometimes send a number for an id or a line."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return " ".join(value.split()) if isinstance(value, str) else ""


class _OutOfTime(Exception):
    pass


class LookupSession:
    """The lookups of one reviewer in one review."""

    def __init__(self, access: ProjectAccess, limits: Limits):
        self._access = access
        self._limits = limits
        self._tokens_left = limits.tokens
        self._rounds_done = 0
        self._tag = secrets.token_hex(6)  # So that no file can contain a matching end marker
        self.lookups: list[Lookup] = []
        self.files_opened: dict[str, list[str]] = {}  # Name to the reasons given
        self.files_matched: set[str] = set()  # Shown only as matching lines of a search
        self.texts: list[str] = []  # File text shown, without line numbers, for checking quotes
        self.limit_reached: Optional[Literal["rounds", "text", "time"]] = None if limits.rounds > 0 else "rounds"

    @property
    def finished(self) -> bool:
        return self.limit_reached is not None

    @property
    def refused(self) -> list[Lookup]:
        return [lookup for lookup in self.lookups if lookup.outcome == "refused"]

    def limit_text(self, tokens: int) -> None:
        """Lower the amount of text still allowed, when the reviewer's context window is nearly full."""
        self._tokens_left = min(self._tokens_left, max(0, tokens))

    def run_round(self, lookups: list[Lookup]) -> str:
        """Run one round and return the text to send back. Reads files, so call it from a thread."""
        self._rounds_done += 1
        results = []
        for number, lookup in enumerate(lookups, 1):
            lookup.round = self._rounds_done
            self.lookups.append(lookup)
            if number > self._limits.per_round:
                lookup.outcome = "over_limit"
            else:
                results.append(self._mark(number, lookup, self._run(lookup)))
        if (skipped := len(lookups) - self._limits.per_round) > 0:
            results.append(
                f"The last {skipped} of your lookups were not run. At most {self._limits.per_round} are run per round."
            )

        if time.monotonic() >= self._limits.deadline:
            self.limit_reached = "time"
        elif self._rounds_done >= self._limits.rounds:
            self.limit_reached = "rounds"
        elif self._tokens_left < MIN_USEFUL_TOKENS:
            self.limit_reached = "text"
        return "\n\n".join([*results, self._what_is_left()])

    def _run(self, lookup: Lookup) -> str:
        try:
            lookup.outcome, text, names, content = getattr(self, f"_{lookup.kind}")(lookup)
        except _OutOfTime:
            lookup.outcome = "over_limit"
            return "The time for this review ran out before this lookup finished."
        if lookup.outcome != "ok":
            return text

        tokens = estimate_tokens(text)
        if tokens > self._tokens_left:
            lookup.outcome = "over_limit"
            return (
                f"This result is about {tokens:,} tokens long, but only {self._tokens_left:,} are left. "
                "Ask for something smaller, such as a range of lines."
            )
        self._tokens_left -= tokens
        lookup.tokens = tokens
        if lookup.kind == "read":
            self.files_opened.setdefault(names[0], []).append(lookup.why)
        elif lookup.kind == "search":
            self.files_matched.update(names)
        self.texts.append(content)
        return text

    # Each kind returns (outcome, text for the reviewer, files whose content it shows, that content)

    def _read(self, lookup: Lookup) -> tuple[Outcome, str, list[str], str]:
        self._check_time()
        text = self._access.read(lookup.target)
        if text is None:
            return ("refused" if self._access.exists(lookup.target) else "not_found"), NOT_AVAILABLE, [], ""

        lines = text.split("\n")
        first, last = 1, len(lines)
        if lookup.lines:
            # Models write ranges in many ways: 10-20, 10:20, L10-L20, "10 to 20", 10-
            numbers = [int(number) for number in re.findall(r"\d+", lookup.lines[:40])]
            open_ended = re.search(r"\d\s*[-–:]\s*(?:end)?\s*$", lookup.lines) is not None
            first = numbers[0] if 1 <= len(numbers) <= 2 else 0
            last = last if open_ended else min(last, numbers[-1]) if numbers else 0
            if not 1 <= first <= last:
                return (
                    "not_found",
                    f"This file has {len(lines)} lines. Ask for lines as first-last, such as 1-50.",
                    [],
                    "",
                )
        numbered = "\n".join(f"{n:4d}│ {lines[n - 1]}" for n in range(first, last + 1))
        return "ok", numbered, [self._access.name_of(lookup.target)], "\n".join(lines[first - 1 : last])

    def _search(self, lookup: Lookup) -> tuple[Outcome, str, list[str], str]:
        wanted = lookup.target.casefold()
        matches, names, excerpts = [], [], []
        for name in self._files_in(lookup.path):
            self._check_time()
            for number, line in enumerate((self._access.read(name) or "").split("\n"), 1):
                position = line.casefold().find(wanted)
                if position < 0:
                    continue
                if len(matches) == MAX_MATCHES:
                    matches.append("There are more matches. Search for something narrower, or in one folder.")
                    return "ok", "\n".join(matches), names, EXCERPT_BREAK.join(excerpts)
                excerpts.append(_excerpt(line, position))
                matches.append(f"{name}:{number}: {excerpts[-1]}")
                if name not in names:
                    names.append(name)
        if not matches:
            return "not_found", "No matches.", [], ""
        return "ok", "\n".join(matches), names, EXCERPT_BREAK.join(excerpts)

    def _find(self, lookup: Lookup) -> tuple[Outcome, str, list[str], str]:
        patterns = {lookup.target, lookup.target.removeprefix("**/")}
        names: list[str] = []
        for name in self._access.files():
            self._check_time()
            if not any(fnmatch(name, pattern) or fnmatch(name.rsplit("/", 1)[-1], pattern) for pattern in patterns):
                continue
            if self._access.read(name) is None:
                continue  # Not even named, such as a file that holds a key
            if len(names) == MAX_NAMES:
                names.append("There are more matches. Use a narrower pattern.")
                break
            names.append(name)
        if not names:
            return "not_found", "No matches.", [], ""
        return "ok", "\n".join(names), [], ""

    def _files_in(self, path: Optional[str]) -> Iterator[str]:
        folder = self._access.name_of(path) if path else "."
        if folder is None:
            return iter(())
        return (n for n in self._access.files() if folder == "." or n == folder or n.startswith(f"{folder}/"))

    def _check_time(self) -> None:
        if time.monotonic() >= self._limits.deadline:
            raise _OutOfTime

    def _mark(self, number: int, lookup: Lookup, text: str) -> str:
        label = " ".join(lookup.target.split())[:MAX_LINE_LENGTH]
        return (
            f"=== BEGIN RESULT {number} {self._tag}: {lookup.kind} {label} ===\n{text}\n"
            f"=== END RESULT {number} {self._tag} ==="
        )

    def _what_is_left(self) -> str:
        if self.finished:
            return "No more lookups will be run. Send your complete final review now, with an empty list of lookups."
        rounds = self._limits.rounds - self._rounds_done
        return (
            f"You have {rounds} round{'s' if rounds > 1 else ''} of lookups and about {self._tokens_left:,} tokens of "
            "text left. Send your complete review again, updated with what you learned. Ask for more only if a "
            "specific doubt remains."
        )


def _excerpt(line: str, position: int) -> str:
    """The part of a line around a match, if the line is long."""
    if len(line) <= MAX_LINE_LENGTH:
        return line.strip()
    start = max(0, position - MAX_LINE_LENGTH // 4)
    end = start + MAX_LINE_LENGTH
    return ("…" if start else "") + line[start:end].strip() + ("…" if end < len(line) else "")
