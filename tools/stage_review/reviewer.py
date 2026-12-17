"""Chooses an outside reviewer, sends it the document, and reads its answer."""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

import config
from debate.errors import ProviderRateLimitError, ProviderUnavailableError
from providers.registry import ModelProviderRegistry
from resilience.registry import get_circuit_breaker, get_rate_limiter
from systemprompts.stage_review_prompts import build_repair_prompt, build_system_prompt, build_user_prompt
from tools.stage_review.material import MATERIAL_SHARE, check_paths, load_material
from tools.stage_review.models import (
    SEVERITIES,
    Finding,
    Independence,
    NotReviewable,
    Review,
    ReviewMaterial,
    StageDefinition,
    StageReviewRequest,
    StageReviewResult,
)
from tools.stage_review.report import ReviewLog, decide_verdict
from tools.stage_review.stages import STAGES
from utils.model_family import get_model_family
from utils.token_utils import estimate_tokens

logger = logging.getLogger(__name__)

# A fallback needs at least this long to be worth starting
MIN_FALLBACK_SECONDS = 90

# Share of the context window a whole request may fill. The rest is for the answer.
REQUEST_SHARE = 0.85


class AnswerFormatError(Exception):
    """The reviewer's answer is not in the required format."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


class _RequestFailed(Exception):
    """A request to a model failed. Carries only the kind of failure."""

    def __init__(self, error_type: str):
        super().__init__(error_type)
        self.error_type = error_type


@dataclass
class Reviewer:
    """A model that can be asked, and where it stands relative to the author."""

    model: str
    family: Optional[str]
    independence: Independence
    provider: Any
    capabilities: Any
    fallback: bool = False

    @property
    def provider_name(self) -> str:
        return self.provider.get_provider_type().value

    @property
    def context_window(self) -> int:
        return self.capabilities.context_window


async def run_stage_review(request: StageReviewRequest) -> StageReviewResult:
    """Review a document. Failures become a "not reviewed" result, never a pass.

    Raises:
        ValueError: A path in the request is relative, forbidden or a folder.
    """
    stage = STAGES[request.stage]
    result = StageReviewResult(definition=stage, request=request, verdict="not_reviewed")

    if not request.outside_review_allowed:
        result.reason = "The request turned outside review off, so nothing was sent to any model."
        return result

    started = time.monotonic()
    check_paths(request)
    reviewers = choose_reviewers(request)
    if not reviewers:
        result.reason = (
            f"No reviewer from a different company than the author ({request.author_family}) is available. "
            "Check STAGE_REVIEW_MODELS and the API keys in .env."
            if request.named_model is None
            else f"The model {request.named_model} is not available."
        )
        return result

    try:
        result.material = await asyncio.to_thread(load_material, request, stage, reviewers[0].context_window)
    except NotReviewable as reason:
        result.reason = str(reason)
        return result

    log = ReviewLog(stage, result.material)
    try:
        result.reviews = [await _review(request, stage, result.material, reviewers, log, started)]
        result.verdict, result.reason = decide_verdict(result.reviews)
    finally:
        await log.write(result)
    return result


def choose_reviewers(request: StageReviewRequest) -> list[Reviewer]:
    """Reviewers to try, in order.

    A model the user named is the only one: they chose which company sees the document.
    """
    if request.named_model:
        reviewer = _find(request.named_model, request.author_family)
        return [reviewer] if reviewer else []

    reviewers = []
    for position, model in enumerate(config.STAGE_REVIEW_MODELS):
        reviewer = _find(model, request.author_family)
        if reviewer and reviewer.independence == "independent":
            reviewer.fallback = position > 0 and _was_passed_over(config.STAGE_REVIEW_MODELS[:position], request)
            reviewers.append(reviewer)
    return reviewers


def _was_passed_over(earlier_models: list[str], request: StageReviewRequest) -> bool:
    """True if an earlier choice would have been used had it been available."""
    return any(get_model_family(model) not in (None, request.author_family) for model in earlier_models)


def _find(model: str, author_family: str) -> Optional[Reviewer]:
    try:
        provider = ModelProviderRegistry.get_provider_for_model(model)
        if provider is None:
            return None
        capabilities = provider.get_capabilities(model)
    except Exception as error:
        logger.warning("Cannot use %s for reviews: %s", model, error)
        return None
    name = capabilities.model_name  # An alias such as "sol" says nothing about the company
    family = get_model_family(name)
    if family is None:
        independence: Independence = "not_verified"
    else:
        independence = "same_family" if family == author_family else "independent"
    return Reviewer(name, family, independence, provider, capabilities)


async def _review(
    request: StageReviewRequest,
    stage: StageDefinition,
    material: ReviewMaterial,
    reviewers: list[Reviewer],
    log: ReviewLog,
    started: float,
) -> Review:
    """Get one review, with at most two requests: one repair or one fallback."""
    deadline = started + config.STAGE_REVIEW_TIMEOUT_SECONDS
    system_prompt = build_system_prompt(stage)
    prompt = build_user_prompt(stage, material, request.focus_note)

    reviewer = reviewers[0]
    attempt = "first"
    raw_answer = None
    error_type = None
    findings: list[Finding] = []

    try:
        raw_answer = await _ask(reviewer, system_prompt, prompt, deadline, attempt, log)
    except _RequestFailed as failure:
        error_type = failure.error_type
        fallback = _fallback(reviewers[1:], material, deadline) if error_type != "timeout" else None
        if fallback:
            reviewer, attempt = fallback, "fallback"
            try:
                raw_answer = await _ask(reviewer, system_prompt, prompt, deadline, attempt, log)
                error_type = None
            except _RequestFailed as second_failure:
                error_type = second_failure.error_type

    if error_type is None:
        try:
            findings = parse_answer(raw_answer, stage)
        except AnswerFormatError as error:
            log.mark_malformed()
            error_type = "malformed_answer"
            if attempt == "first":
                try:
                    repair = build_repair_prompt(prompt, raw_answer, error.problems)
                    raw_answer = await _ask(reviewer, system_prompt, repair, deadline, "repair", log)
                    findings = parse_answer(raw_answer, stage)
                    error_type = None
                except _RequestFailed:
                    pass  # Still a malformed answer, which the caller can read
                except AnswerFormatError:
                    log.mark_malformed()

    return Review(
        model=reviewer.model,
        family=reviewer.family,
        independence=reviewer.independence,
        fallback=reviewer.fallback,
        findings=_finish(findings, material),
        error_type=error_type,
        raw_answer=raw_answer if error_type == "malformed_answer" else None,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _fallback(candidates: list[Reviewer], material: ReviewMaterial, deadline: float) -> Optional[Reviewer]:
    """The next reviewer that can take the same material, if there is time for one."""
    if deadline - time.monotonic() < MIN_FALLBACK_SECONDS:
        return None
    for candidate in candidates:
        if material.tokens <= candidate.context_window * MATERIAL_SHARE:
            candidate.fallback = True
            return candidate
    return None


async def _ask(
    reviewer: Reviewer, system_prompt: str, prompt: str, deadline: float, attempt: str, log: ReviewLog
) -> str:
    """Send one request, within the deadline and the provider's limits. Logs the outcome."""
    started = time.monotonic()
    response = None
    error_type = None
    try:
        if estimate_tokens(system_prompt) + estimate_tokens(prompt) > reviewer.context_window * REQUEST_SHARE:
            raise _RequestFailed("request_too_long")
        response = await asyncio.wait_for(_call(reviewer, system_prompt, prompt), max(0, deadline - started))
    except _RequestFailed as failure:
        error_type = failure.error_type
    except asyncio.TimeoutError:
        error_type = "timeout"
    except ProviderRateLimitError:
        error_type = "rate_limited"
    except ProviderUnavailableError:
        error_type = "provider_unavailable"
    except Exception as error:
        error_type = "provider_error"
        logger.warning("Stage review request to %s failed: %s: %s", reviewer.model, type(error).__name__, error)

    log.add(
        attempt=attempt,
        model=reviewer.model,
        provider=reviewer.provider_name,
        usage=getattr(response, "usage", None),
        latency_ms=int((time.monotonic() - started) * 1000),
        error_type=error_type,
    )
    if error_type:
        raise _RequestFailed(error_type)
    logger.debug("Stage review answer from %s (%s): %s", reviewer.model, attempt, response.content)
    return response.content or ""


async def _call(reviewer: Reviewer, system_prompt: str, prompt: str):
    limiter = get_rate_limiter(reviewer.provider_name)
    breaker = get_circuit_breaker(reviewer.provider_name)

    await limiter.acquire()
    try:
        probe = await breaker.check()
    except ProviderUnavailableError:
        await limiter.release()  # Nothing was sent
        raise

    try:
        response = await asyncio.to_thread(
            reviewer.provider.generate_content,
            prompt=prompt,
            model_name=reviewer.model,
            system_prompt=system_prompt,
            temperature=reviewer.capabilities.get_effective_temperature(config.TEMPERATURE_ANALYTICAL),
            thinking_mode="high",
        )
    except asyncio.CancelledError:
        # Our own time limit, or the user stopped the review: no verdict on the provider's health
        await breaker.release_probe(probe)
        raise
    except Exception:
        await breaker.record_failure()
        raise
    await breaker.record_success()
    return response


def parse_answer(text: str, stage: StageDefinition) -> list[Finding]:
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
    except RecursionError:
        raise AnswerFormatError(["The answer is not valid JSON: it is nested too deeply."]) from None

    items = data.get("findings")
    if not isinstance(items, list):
        raise AnswerFormatError(['"findings" must be a list.'])

    problems: list[str] = []
    findings = [_parse_finding(item, number, stage, problems) for number, item in enumerate(items, 1)]
    if problems:
        raise AnswerFormatError(problems)
    return findings


def _parse_finding(item: Any, number: int, stage: StageDefinition, problems: list[str]) -> Optional[Finding]:
    where = f"Finding {number}"
    if not isinstance(item, dict):
        problems.append(f"{where} must be an object.")
        return None

    before = len(problems)
    texts = {}
    for name in ("severity", "focus_area", "location", "problem", "remedy"):
        value = item.get(name)
        if not isinstance(value, str) or not value.strip():
            problems.append(f'{where}: "{name}" must be text.')
        else:
            texts[name] = value.strip()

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
    return Finding(id="", quote=(quote or "").strip() or None, requirement_ids=ids, **texts)


def _finish(findings: list[Finding], material: ReviewMaterial) -> list[Finding]:
    """Check quotes, sort by severity and then document order, and number the findings."""
    texts = [_squash(material.primary.raw_text), *(_squash(r.raw_text) for r in material.references)]
    positions = {}
    for index, finding in enumerate(findings):
        position = None
        if finding.quote:
            quote = _squash(finding.quote)
            finding.quote_found = any(quote in text for text in texts)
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
