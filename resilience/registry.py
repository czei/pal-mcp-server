"""
Shared rate limiters and circuit breakers, one of each per provider.

Limits apply to a provider as a whole, so everything that calls it must share them.
"""

import config
from resilience.circuit_breaker import CircuitBreaker
from resilience.rate_limiter import TokenBucketRateLimiter

DEFAULT_RPM = 60

_limiters: dict[str, TokenBucketRateLimiter] = {}
_breakers: dict[str, CircuitBreaker] = {}


def get_rate_limiter(provider_name: str) -> TokenBucketRateLimiter:
    """Return the limiter for a provider ("openai", "google", ...)."""
    if provider_name not in _limiters:
        rpm = getattr(config, f"RATE_LIMIT_RPM_{provider_name.upper()}", DEFAULT_RPM)
        _limiters[provider_name] = TokenBucketRateLimiter(provider_name, rpm)
    return _limiters[provider_name]


def get_circuit_breaker(provider_name: str) -> CircuitBreaker:
    """Return the circuit breaker for a provider."""
    if provider_name not in _breakers:
        _breakers[provider_name] = CircuitBreaker(
            provider_name,
            failure_threshold=config.CIRCUIT_BREAKER_FAILURE_THRESHOLD,
            reset_timeout_ms=config.CIRCUIT_BREAKER_RESET_TIMEOUT_MS,
        )
    return _breakers[provider_name]


def reset() -> None:
    """Forget all state. For tests."""
    _limiters.clear()
    _breakers.clear()
