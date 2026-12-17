"""Chooses an outside reviewer, sends it the document, and reads its answer."""

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional

import config
from debate.errors import ProviderRateLimitError, ProviderUnavailableError
from providers.registry import ModelProviderRegistry
from resilience.registry import get_circuit_breaker, get_rate_limiter
from systemprompts.stage_review_prompts import (
    build_lookup_prompt,
    build_repair_prompt,
    build_system_prompt,
    build_user_prompt,
)
from tools.project_lookup.access import ProjectAccess
from tools.project_lookup.lookup import Limits, Lookup, LookupSession
from tools.stage_review.answer import Answer, AnswerFormatError, FindingTracker, finish_findings, parse_answer
from tools.stage_review.material import MATERIAL_SHARE, check_paths, load_material
from tools.stage_review.models import (
    Independence,
    NotReviewable,
    PriorStatus,
    Review,
    ReviewMaterial,
    StageDefinition,
    StageReviewRequest,
    StageReviewResult,
)
from tools.stage_review.report import FAILURES, ReviewLog, decide_verdict
from tools.stage_review.stages import STAGES
from utils.model_family import get_model_family
from utils.token_utils import estimate_tokens

logger = logging.getLogger(__name__)

# A fallback needs at least this long to be worth starting
MIN_FALLBACK_SECONDS = 90

# Share of the context window a whole request may fill. The rest is for the answer.
REQUEST_SHARE = 0.85

# Room for the markers and instructions around the results of a round of lookups
ROUND_OVERHEAD_TOKENS = 500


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

    access = None
    if not request.allow_lookups:
        result.lookups_off = "lookups were turned off for this review"
    else:
        access = await asyncio.to_thread(ProjectAccess.for_document, request.primary_document)
        if access is None:
            result.lookups_off = "the document is not in a project under git"

    log = ReviewLog(stage, result.material)
    try:
        result.reviews = [await _review(request, stage, result.material, reviewers, access, log, started)]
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
    access: Optional[ProjectAccess],
    log: ReviewLog,
    started: float,
) -> Review:
    """Get one review: a full first answer, then as many rounds of lookups as the reviewer needs."""
    deadline = started + config.STAGE_REVIEW_TIMEOUT_SECONDS
    session = None
    if access:
        limits = Limits(
            rounds=config.STAGE_REVIEW_MAX_LOOKUP_ROUNDS,
            per_round=config.STAGE_REVIEW_MAX_LOOKUPS_PER_ROUND,
            tokens=config.STAGE_REVIEW_MAX_LOOKUP_TOKENS,
            deadline=deadline,
        )
        session = LookupSession(access, limits)
    chat = _Chat(
        stage=stage,
        system_prompt=build_system_prompt(stage, limits if session else None, bool(request.prior_findings)),
        prompt=build_user_prompt(stage, material, request.focus_note, request.prior_findings),
        deadline=deadline,
        log=log,
        lookups_allowed=session is not None,
    )

    reviewer, answer, error_type = await _first_answer(chat, reviewers, material)
    review = Review(
        model=reviewer.model,
        family=reviewer.family,
        independence=reviewer.independence,
        fallback=reviewer.fallback,
        error_type=error_type,
        raw_answer=chat.raw_answer if error_type == "malformed_answer" else None,
    )
    if answer:
        tracker = FindingTracker(answer)
        review.open_checks = answer.open_checks
        review.suggestions = answer.suggestions or []
        prior = dict(answer.prior)
        if session:
            await _follow_hunches(chat, reviewer, answer, session, tracker, review, prior)
        review.prior_status = [
            PriorStatus(finding, *prior.get(finding.id, ("unclear", "The reviewer did not mention it.")))
            for finding in request.prior_findings
        ]
        review.first_findings = tracker.first_findings
        review.findings = finish_findings(tracker.findings, material, session.texts if session else [])
        review.withdrawn = tracker.withdrawn
    review.usage = log.usage()
    review.duration_ms = int((time.monotonic() - started) * 1000)
    return review


@dataclass
class _Chat:
    """What stays the same from request to request with one reviewer, and what has been said so far."""

    stage: StageDefinition
    system_prompt: str
    prompt: str
    deadline: float
    log: ReviewLog
    lookups_allowed: bool
    raw_answer: Optional[str] = None

    async def ask(self, reviewer: Reviewer, attempt: str, round_number: int = 0, lookups: Sequence[Lookup] = ()):
        """Send the conversation so far, and read the answer.

        Raises:
            _RequestFailed: No answer came.
            AnswerFormatError: An answer came, but could not be read.
        """
        self.raw_answer = await _ask(
            reviewer, self.system_prompt, self.prompt, self.deadline, attempt, self.log, round_number, lookups
        )
        try:
            return parse_answer(self.raw_answer, self.stage, self.lookups_allowed)
        except AnswerFormatError:
            self.log.mark_malformed()
            raise


async def _first_answer(
    chat: _Chat, reviewers: list[Reviewer], material: ReviewMaterial
) -> tuple[Reviewer, Optional[Answer], Optional[str]]:
    """Get a full review, with at most two requests: one repair or one fallback."""
    reviewer = reviewers[0]
    try:
        return reviewer, await chat.ask(reviewer, "first"), None
    except _RequestFailed as failure:
        fallback = _fallback(reviewers[1:], material, chat.deadline) if failure.error_type != "timeout" else None
        if not fallback:
            return reviewer, None, failure.error_type
        try:
            return fallback, await chat.ask(fallback, "fallback"), None
        except _RequestFailed as second_failure:
            return fallback, None, second_failure.error_type
        except AnswerFormatError:
            return fallback, None, "malformed_answer"
    except AnswerFormatError as error:
        chat.prompt = build_repair_prompt(chat.prompt, chat.raw_answer, error.problems)
        try:
            return reviewer, await chat.ask(reviewer, "repair"), None
        except (_RequestFailed, AnswerFormatError):
            return reviewer, None, "malformed_answer"  # The caller can still read what did come


async def _follow_hunches(
    chat: _Chat,
    reviewer: Reviewer,
    answer: Answer,
    session: LookupSession,
    tracker: FindingTracker,
    review: Review,
    prior: dict,
) -> None:
    """Run the lookups the reviewer asks for, until it is done, a limit is reached or a request fails.

    Findings already made are kept whatever happens here.
    """
    round_number = 0
    while answer.lookups:
        if session.finished:
            review.stopped_early = f"it reached its limit on {session.limit_reached}"
            review.open_checks = _open_checks(answer)
            break

        round_number += 1
        used = estimate_tokens(chat.system_prompt) + estimate_tokens(chat.prompt) + estimate_tokens(chat.raw_answer)
        session.limit_text(int(reviewer.context_window * REQUEST_SHARE) - used - ROUND_OVERHEAD_TOKENS)
        try:
            try:
                results = await asyncio.to_thread(session.run_round, answer.lookups)
            except Exception:
                logger.exception("A round of lookups failed")
                raise _RequestFailed("lookup_failed") from None
            chat.prompt = build_lookup_prompt(chat.prompt, chat.raw_answer, results)
            if session.limit_reached == "time":
                raise _RequestFailed("timeout")
            following = await chat.ask(reviewer, "lookup", round_number, answer.lookups[:])
        except (_RequestFailed, AnswerFormatError) as error:
            kind = error.error_type if isinstance(error, _RequestFailed) else "malformed_answer"
            review.stopped_early = f"{reviewer.model} {FAILURES[kind]}"
            review.open_checks = _open_checks(answer)
            break
        tracker.update(following, round_number)
        prior.update(following.prior)
        review.open_checks = following.open_checks
        if following.suggestions is not None:
            review.suggestions = following.suggestions
        answer = following

    review.lookups = session.lookups
    review.files_opened = session.files_opened
    review.files_matched = sorted(session.files_matched)


def _open_checks(answer: Answer) -> list[str]:
    """Doubts left over when a review ends before its last lookups were considered."""
    return [*answer.open_checks, *(lookup.why for lookup in answer.lookups)]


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
    reviewer: Reviewer,
    system_prompt: str,
    prompt: str,
    deadline: float,
    attempt: str,
    log: ReviewLog,
    round_number: int,
    lookups: Sequence[Lookup],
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
        round_number=round_number,
        lookups=lookups,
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
