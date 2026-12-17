# Copyright 2026 — Multi-Model Agent Teams (fork of PAL MCP Server)
# Original work Copyright 2024-2025 Fahad Gilani / Beehive Innovations
# Licensed under the Apache License, Version 2.0

"""
Circuit breaker for per-provider health tracking.

Prevents retrying consistently failing providers. After failure_threshold
consecutive failures, the circuit opens and all calls fail immediately
for reset_timeout_ms. After timeout, a single probe call is allowed.
"""

import asyncio
import logging
import time
from enum import Enum
from typing import Optional

from debate.errors import ProviderUnavailableError

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Failing — reject all calls
    HALF_OPEN = "half_open"  # Probing — allow one call


class CircuitBreaker:
    """Per-provider circuit breaker with configurable thresholds."""

    def __init__(
        self,
        provider: str,
        failure_threshold: int = 3,
        reset_timeout_ms: int = 60000,
    ):
        """
        Args:
            provider: Provider name.
            failure_threshold: Consecutive failures before opening circuit.
            reset_timeout_ms: Time before attempting a probe after opening.
        """
        self.provider = provider
        self.failure_threshold = failure_threshold
        self.reset_timeout_ms = reset_timeout_ms

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure_time: float = 0.0
        self._probe_started: Optional[float] = None  # Set while a probe call is running
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        """Current circuit state."""
        return self._state

    async def check(self) -> Optional[float]:
        """
        Check if a call is allowed. Raises if circuit is open.

        Returns a token if this call is the probe, for release_probe(). Otherwise None.

        Transitions OPEN → HALF_OPEN if reset timeout has elapsed.

        Raises:
            ProviderUnavailableError: If circuit is open.
        """
        async with self._lock:
            if self._state == CircuitState.CLOSED:
                return None

            if self._state == CircuitState.OPEN:
                elapsed_ms = (time.monotonic() - self._last_failure_time) * 1000
                if elapsed_ms >= self.reset_timeout_ms:
                    self._state = CircuitState.HALF_OPEN
                    self._probe_started = time.monotonic()
                    logger.info(
                        f"Circuit breaker for '{self.provider}' → HALF_OPEN " f"(probing after {elapsed_ms:.0f}ms)"
                    )
                    return self._probe_started  # Allow probe call
                raise ProviderUnavailableError(
                    provider=self.provider,
                    reason=f"Circuit breaker open (resets in " f"{self.reset_timeout_ms - elapsed_ms:.0f}ms)",
                )

            # HALF_OPEN: one probe at a time. A probe whose caller never reported back stops
            # counting after the reset timeout, so it cannot block the provider for good.
            if self._probe_started is not None:
                if (time.monotonic() - self._probe_started) * 1000 < self.reset_timeout_ms:
                    raise ProviderUnavailableError(
                        provider=self.provider,
                        reason="Circuit breaker half open (another call is testing the provider)",
                    )
            self._probe_started = time.monotonic()
            return self._probe_started

    async def release_probe(self, token: Optional[float]) -> None:
        """Free the probe slot when the probe was cancelled, without counting success or failure.

        Does nothing for a call that was not the current probe.
        """
        async with self._lock:
            if token is not None and token == self._probe_started:
                self._probe_started = None

    async def record_success(self) -> None:
        """Record a successful call. Closes circuit if half-open."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                logger.info(f"Circuit breaker for '{self.provider}' → CLOSED (probe succeeded)")
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._probe_started = None

    async def record_failure(self) -> None:
        """Record a failed call. Opens circuit if threshold reached."""
        async with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()
            self._probe_started = None

            if self._state == CircuitState.HALF_OPEN:
                # Probe failed — reopen
                self._state = CircuitState.OPEN
                logger.warning(f"Circuit breaker for '{self.provider}' → OPEN " f"(probe failed)")
            elif self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                logger.warning(
                    f"Circuit breaker for '{self.provider}' → OPEN " f"({self._failure_count} consecutive failures)"
                )

    async def reset(self) -> None:
        """Force reset to closed state."""
        async with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._probe_started = None
