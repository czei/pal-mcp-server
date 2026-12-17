"""Rate limiters and circuit breakers are shared per provider."""

import asyncio

import pytest

import config
from debate.errors import ProviderUnavailableError
from resilience import registry
from resilience.circuit_breaker import CircuitBreaker, CircuitState


@pytest.fixture(autouse=True)
def fresh_registry():
    registry.reset()
    yield
    registry.reset()


def test_same_provider_shares_and_others_do_not():
    assert registry.get_rate_limiter("openai") is registry.get_rate_limiter("openai")
    assert registry.get_circuit_breaker("openai") is registry.get_circuit_breaker("openai")
    assert registry.get_rate_limiter("openai") is not registry.get_rate_limiter("google")
    assert registry.get_circuit_breaker("openai") is not registry.get_circuit_breaker("google")


def test_limits_come_from_config(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_RPM_GOOGLE", 7)
    monkeypatch.setattr(config, "CIRCUIT_BREAKER_FAILURE_THRESHOLD", 2)
    monkeypatch.setattr(config, "CIRCUIT_BREAKER_RESET_TIMEOUT_MS", 1234)

    assert registry.get_rate_limiter("google").rpm == 7
    assert registry.get_circuit_breaker("google").failure_threshold == 2
    assert registry.get_circuit_breaker("google").reset_timeout_ms == 1234
    assert registry.get_rate_limiter("minimax").rpm == 60  # no setting of its own


async def _half_open_breaker(reset_timeout_ms=20):
    breaker = CircuitBreaker("p", failure_threshold=1, reset_timeout_ms=reset_timeout_ms)
    await breaker.record_failure()
    await asyncio.sleep(reset_timeout_ms / 1000 + 0.01)
    return breaker


async def _allowed(breaker):
    try:
        await breaker.check()
        return True
    except ProviderUnavailableError:
        return False


@pytest.mark.asyncio
async def test_only_one_probe_while_half_open():
    breaker = await _half_open_breaker()
    results = await asyncio.gather(*(_allowed(breaker) for _ in range(3)))
    assert sorted(results) == [False, False, True]

    await breaker.record_success()
    assert breaker.state == CircuitState.CLOSED
    assert await _allowed(breaker) and await _allowed(breaker)


@pytest.mark.asyncio
async def test_a_cancelled_probe_frees_the_slot():
    breaker = await _half_open_breaker(reset_timeout_ms=200)
    probe = await breaker.check()
    assert not await _allowed(breaker)
    await breaker.release_probe(probe)
    assert await _allowed(breaker)


@pytest.mark.asyncio
async def test_cancelling_an_older_call_does_not_free_the_slot():
    breaker = CircuitBreaker("p", failure_threshold=1, reset_timeout_ms=200)
    older_call = await breaker.check()  # Allowed while the circuit was closed
    await breaker.record_failure()
    await asyncio.sleep(0.21)
    assert await _allowed(breaker)
    await breaker.release_probe(older_call)
    assert not await _allowed(breaker)


@pytest.mark.asyncio
async def test_a_probe_nobody_reports_on_does_not_block_forever():
    breaker = await _half_open_breaker()
    assert await _allowed(breaker)
    await asyncio.sleep(0.03)
    assert await _allowed(breaker)
