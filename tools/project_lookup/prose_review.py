"""A review in prose by one model that can open project files, over several rounds.

The message format is set out in specs/002-speckit-stage-reviews/contracts/reviewer-messages.md.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Optional

from systemprompts.stage_review_prompts import build_lookup_prompt
from tools.project_lookup.lookup import (
    REQUEST_SHARE,
    ROUND_OVERHEAD_TOKENS,
    Limits,
    Lookup,
    LookupSession,
    parse_lookups,
)
from utils.token_utils import estimate_tokens

logger = logging.getLogger(__name__)

# A follow-up shorter than this is a remark such as "nothing changed", not the whole review again
MIN_SHARE_OF_REVIEW = 1 / 3

_LOOKUPS = re.compile(r'^[ \t]*\{\s*"lookups"\s*:', re.MULTILINE)
_FENCE_BEFORE = re.compile(r"```[ \t]*(?:json)?[ \t]*\n\s*\Z", re.IGNORECASE)
_FENCE_AFTER = re.compile(r"\s*```[ \t]*(?:\n|\Z)")


async def review_with_lookups(
    ask: Callable[[str], str], prompt: str, session: LookupSession, limits: Limits, context_window: int
) -> dict:
    """Get a full review, then run the lookups the reviewer asks for until it is done or a limit is reached.

    `ask` sends a conversation and waits for the answer. If it fails for the first answer, the error is passed
    on. Later failures end the review with the last good answer.
    """
    # Not cut off at the deadline: without lookups, a slow model may take as long as it needs
    answer = await asyncio.to_thread(ask, prompt)
    logger.debug("Code review, first answer: %s", answer)
    first, lookups, problem = split_lookups(answer)
    if not lookups and not problem:
        return _as_result(first)

    review, updated = first, False
    stopped: Optional[str] = None
    while lookups:
        if session.finished or time.monotonic() >= limits.deadline:
            stopped = f"it reached its limit on {session.limit_reached or 'time'}"
            break
        used = estimate_tokens(prompt) + estimate_tokens(answer)
        session.limit_text(int(context_window * REQUEST_SHARE) - used - ROUND_OVERHEAD_TOKENS)
        try:
            results = await asyncio.to_thread(session.run_round, lookups)
            prompt = build_lookup_prompt(prompt, answer, results)
            answer = await asyncio.wait_for(asyncio.to_thread(ask, prompt), max(0, limits.deadline - time.monotonic()))
        except (asyncio.TimeoutError, TimeoutError):
            stopped = "the reviewer did not answer in time"
            break
        except Exception as error:
            logger.warning("A round of lookups in a code review failed", exc_info=True)
            stopped = f"a request failed ({type(error).__name__})"
            break
        logger.debug("Code review, answer after lookups: %s", answer)
        latest, following, problem = split_lookups(answer)
        if latest and not _json_object(latest):
            updated = True
            if len(latest) >= len(review) * MIN_SHARE_OF_REVIEW:
                review = latest
            else:
                review = f"{review}\n\n**After opening files:** {latest}"
        elif not following:
            stopped = "the reviewer's last answer was not a review"
            break
        lookups = following
    if problem:
        stopped = f"the files the reviewer asked for could not be read from its answer: {problem}"

    if not review:
        raise ValueError(f"The reviewer asked for files but sent no review: {stopped}")
    result = _as_result(review)
    if updated and first:
        result["note"] = (
            "The reviewer opened project files that were not listed, then updated its review. Compare with "
            "review_before_lookups: a finding that is gone should be under 'Withdrawn' with a reason."
        )
        result["review_before_lookups"] = first
    if session.files_opened:
        result["files_opened"] = session.files_opened
    if only_matched := sorted(session.files_matched - set(session.files_opened)):
        result["files_searched_only"] = only_matched
    if session.refused:
        result["lookups_refused"] = [f"{lookup.target} ({lookup.why})" for lookup in session.refused]
    if stopped:
        result["stopped_early"] = stopped
        result["open_checks"] = [lookup.why for lookup in lookups]
    return result


def split_lookups(answer: str) -> tuple[str, list[Lookup], Optional[str]]:
    """Separate a review from the lookups at its end. Returns (review, lookups, what could not be read)."""
    starts = list(_LOOKUPS.finditer(answer))
    if not starts:
        return answer.strip(), [], None
    start = starts[-1].end() - len(starts[-1].group().lstrip())
    try:
        block, end = json.JSONDecoder().raw_decode(answer, start)
    except (json.JSONDecodeError, RecursionError) as error:
        return answer.strip(), [], str(error)

    before, after = answer[:start], answer[end:]
    if fence := _FENCE_BEFORE.search(before):
        before, after = before[: fence.start()], _FENCE_AFTER.sub("", after, count=1)
    review = "\n".join(part for part in (before.strip(), after.strip()) if part)

    if not isinstance(block["lookups"], list):
        return review, [], '"lookups" must be a list.'
    problems: list[str] = []
    lookups = parse_lookups(block["lookups"], problems)
    return review, lookups, None if lookups or not problems else " ".join(problems)


def _as_result(review: str) -> dict:
    """In the form every workflow tool uses for the outside model's answer."""
    if not review:
        return {"error": "No response from model", "status": "empty_response"}
    return _json_object(review) or {
        "status": "analysis_complete",
        "raw_analysis": review,
        "format": "text",
        "note": "Analysis provided in plain text format",
    }


def _json_object(text: str) -> Optional[dict]:
    """The text as a JSON object, if that is all it is, such as a request for a smaller scope."""
    whole = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    try:
        value = json.loads(whole[1] if whole else text)
    except (json.JSONDecodeError, RecursionError):
        return None
    return value if isinstance(value, dict) else None
