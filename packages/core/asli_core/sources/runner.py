"""AdapterRunner: the only way adapters are called.

Every call passes, in order: kill switch -> compliance flags -> circuit breaker ->
rate limiter -> timeout + retries. Each outcome is counted in `metrics`.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from asli_core.domain import PlatformId
from asli_core.sources.base import ComplianceFlags, DataSourceAdapter, SourceItem, Use

log = logging.getLogger(__name__)
T = TypeVar("T")

MOCK_ADAPTER_ID = "mock"


class AdapterBlocked(Exception):
    """The adapter may not run (compliance flags, kill switch, unknown adapter)."""

    def __init__(self, adapter_id: str, reason: str) -> None:
        super().__init__(f"adapter {adapter_id!r} blocked by compliance flags: {reason}")
        self.adapter_id = adapter_id
        self.reason = reason


class CircuitOpen(Exception):
    def __init__(self, adapter_id: str, retry_after_s: float) -> None:
        super().__init__(f"circuit open for adapter {adapter_id!r}; retry in {retry_after_s:.0f}s")
        self.adapter_id = adapter_id
        self.retry_after_s = retry_after_s


class RateLimited(Exception):
    def __init__(self, adapter_id: str) -> None:
        super().__init__(f"rate limit wait too long for adapter {adapter_id!r}")
        self.adapter_id = adapter_id


class RateLimiter(Protocol):
    async def acquire(self, key: str, rate_per_s: float, burst: float) -> float:
        """Take one token. Returns 0 if granted, else seconds to wait before retrying."""
        ...


class FlagsLoader(Protocol):
    def __call__(self, adapter_id: str) -> Awaitable[ComplianceFlags | None]: ...


class InMemoryTokenBucket:
    """Single-process token bucket (tests, local tools)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._state: dict[str, tuple[float, float]] = {}

    async def acquire(self, key: str, rate_per_s: float, burst: float) -> float:
        now = self._clock()
        tokens, last = self._state.get(key, (burst, now))
        tokens = min(burst, tokens + (now - last) * rate_per_s)
        if tokens >= 1:
            self._state[key] = (tokens - 1, now)
            return 0.0
        self._state[key] = (tokens, now)
        return (1 - tokens) / rate_per_s


@dataclass
class _Breaker:
    failures: int = 0
    opened_until: float = 0.0


def kill_switch_from_env() -> bool:
    return os.environ.get("SOURCES_KILL_SWITCH", "0").strip().lower() in {"1", "true", "yes"}


class AdapterRunner:
    def __init__(
        self,
        adapters: dict[str, DataSourceAdapter],
        flags_loader: FlagsLoader,
        rate_limiter: RateLimiter,
        *,
        environment: str = "local",
        kill_switch: bool | None = None,
        timeout_s: float = 10.0,
        max_retries: int = 2,
        backoff_base_s: float = 0.5,
        breaker_threshold: int = 5,
        breaker_cooldown_s: float = 600.0,
        max_rate_wait_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.adapters = adapters
        self._flags_loader = flags_loader
        self._limiter = rate_limiter
        self.environment = environment
        self._kill_switch = kill_switch
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self.breaker_threshold = breaker_threshold
        self.breaker_cooldown_s = breaker_cooldown_s
        self.max_rate_wait_s = max_rate_wait_s
        self._clock = clock
        self._sleep = sleep
        self._breakers: dict[str, _Breaker] = {}
        self.metrics: Counter[tuple[str, str, str]] = Counter()

    @property
    def kill_switch(self) -> bool:
        return kill_switch_from_env() if self._kill_switch is None else self._kill_switch

    # --- guards ----------------------------------------------------------------------------

    async def check(self, adapter_id: str, use: Use) -> ComplianceFlags:
        """Return the adapter's flags if it may run for `use`, else raise AdapterBlocked."""
        reason: str | None = None
        flags: ComplianceFlags | None = None
        if self.kill_switch:
            reason = "kill_switch"
        elif adapter_id not in self.adapters:
            reason = "unknown_adapter"
        else:
            flags = await self._flags_loader(adapter_id)
            if flags is None:
                reason = "no_flags"
            else:
                # The mock carries no third-party terms, so outside production it does not
                # need tos_reviewed. `enabled` is always honoured (it is the off switch).
                dev_mock = adapter_id == MOCK_ADAPTER_ID and self.environment != "production"
                if not flags.enabled:
                    reason = "disabled"
                elif not dev_mock and not flags.tos_reviewed:
                    reason = "tos_not_reviewed"
                elif use not in flags.allowed_uses:
                    reason = f"use_not_allowed:{use}"
        if reason is not None or flags is None:
            self.metrics[(adapter_id, "check", "blocked")] += 1
            log.warning("adapter blocked by compliance flags: %s (%s)", adapter_id, reason)
            raise AdapterBlocked(adapter_id, reason or "no_flags")
        return flags

    def _breaker_check(self, adapter_id: str) -> None:
        b = self._breakers.setdefault(adapter_id, _Breaker())
        now = self._clock()
        if b.opened_until > now:
            raise CircuitOpen(adapter_id, b.opened_until - now)

    def _record(self, adapter_id: str, ok: bool) -> None:
        b = self._breakers.setdefault(adapter_id, _Breaker())
        if ok:
            b.failures = 0
            b.opened_until = 0.0
            return
        b.failures += 1
        if b.failures >= self.breaker_threshold:
            b.opened_until = self._clock() + self.breaker_cooldown_s
            b.failures = 0
            log.error("adapter circuit opened: %s", adapter_id)

    def circuit_open(self, adapter_id: str) -> bool:
        b = self._breakers.get(adapter_id)
        return bool(b and b.opened_until > self._clock())

    async def _take_token(self, adapter_id: str, flags: ComplianceFlags) -> None:
        waited = 0.0
        burst = max(1.0, flags.max_rps)
        while True:
            wait = await self._limiter.acquire(f"src:rl:{adapter_id}", flags.max_rps, burst)
            if wait <= 0:
                return
            if waited + wait > self.max_rate_wait_s:
                self.metrics[(adapter_id, "rate", "rejected")] += 1
                raise RateLimited(adapter_id)
            waited += wait
            await self._sleep(wait)

    # --- calls -----------------------------------------------------------------------------

    async def _call(
        self,
        adapter_id: str,
        op: str,
        use: Use,
        fn: Callable[[DataSourceAdapter], Awaitable[T]],
    ) -> T:
        flags = await self.check(adapter_id, use)
        self._breaker_check(adapter_id)
        adapter = self.adapters[adapter_id]
        attempt = 0
        while True:
            await self._take_token(adapter_id, flags)
            try:
                result = await asyncio.wait_for(fn(adapter), timeout=self.timeout_s)
            except Exception as exc:
                self._record(adapter_id, ok=False)
                self.metrics[(adapter_id, op, "error")] += 1
                log.warning("adapter %s %s failed (attempt %d): %r", adapter_id, op, attempt, exc)
                if attempt >= self.max_retries or self.circuit_open(adapter_id):
                    raise
                await self._sleep(self.backoff_base_s * (2**attempt))
                attempt += 1
                continue
            self._record(adapter_id, ok=True)
            self.metrics[(adapter_id, op, "ok")] += 1
            return result

    async def search(
        self,
        adapter_id: str,
        platform_id: PlatformId,
        query: str,
        pincode: str,
        lat: float,
        lng: float,
        *,
        use: Use,
    ) -> list[SourceItem]:
        return await self._call(
            adapter_id,
            "search",
            use,
            lambda a: a.search(platform_id, query, pincode, lat, lng),
        )

    async def get_item(
        self,
        adapter_id: str,
        platform_id: PlatformId,
        platform_ref: str,
        pincode: str,
        lat: float,
        lng: float,
        *,
        use: Use,
    ) -> SourceItem | None:
        return await self._call(
            adapter_id,
            "get_item",
            use,
            lambda a: a.get_item(platform_id, platform_ref, pincode, lat, lng),
        )
