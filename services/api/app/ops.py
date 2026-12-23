"""Operational metrics in Redis and the alert watchdog.

The API records per-minute request and 5xx counts and compare latencies; jobs record heartbeats.
`watchdog` (worker cron, every minute) evaluates the alert rules and posts to ALERT_WEBHOOK_URL
(Slack/Discord-compatible JSON) at most once per rule per 30 minutes. Uptime is checked from
outside (see docs/runbooks/monitoring.md).
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.db.models import FeatureFlag, FeeDriftAlert

log = logging.getLogger(__name__)
WINDOW_MIN = 5
TTL_S = 3600
ARQ_QUEUE = "arq:queue"

# Alert thresholds (docs/runbooks/monitoring.md).
MAX_5XX_RATIO = 0.02
MIN_REQUESTS = 50
MAX_COMPARE_P95_MS = 1500
MIN_COMPARE_SAMPLES = 20
MAX_QUEUE_DEPTH = 1000
RETENTION_MAX_AGE_S = 26 * 3600
ALERT_COOLDOWN_S = 1800


def _minute(ts: float | None = None) -> int:
    return int((ts or time.time()) // 60)


async def record_request(
    redis: Redis, status: int, path: str, ms: float, now: float | None = None
) -> None:
    m = _minute(now)
    key = f"ops:req:{m}"
    pipe = redis.pipeline()
    pipe.hincrby(key, "total", 1)
    if status >= 500:
        pipe.hincrby(key, "5xx", 1)
    pipe.expire(key, TTL_S)
    if path == "/v1/compare":
        lk = f"ops:compare_ms:{m}"
        pipe.rpush(lk, round(ms, 1))
        pipe.expire(lk, TTL_S)
    await pipe.execute()


class OpsMetricsMiddleware:
    """Pure ASGI middleware (no BaseHTTPMiddleware overhead); never fails a request."""

    def __init__(self, app: ASGIApp, redis_factory: Callable[[], Redis]) -> None:
        self.app = app
        self.redis_factory = redis_factory
        self._redis: Redis | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status = 500

        async def _send(msg: Message) -> None:
            nonlocal status
            if msg["type"] == "http.response.start":
                status = int(msg["status"])
            await send(msg)

        try:
            await self.app(scope, receive, _send)
        finally:
            path = scope.get("path", "")
            if path.startswith(("/v1/", "/b2b/")) and path != "/v1/health":
                try:
                    if self._redis is None:
                        self._redis = self.redis_factory()
                    await record_request(
                        self._redis, status, path, (time.perf_counter() - start) * 1000
                    )
                except Exception:  # noqa: BLE001 - metrics must never break requests
                    log.debug("ops metrics unavailable", exc_info=True)


async def heartbeat(redis: Redis, name: str, ok: bool, detail: str = "") -> None:
    await redis.set(
        f"ops:job:{name}",
        json.dumps({"ok": ok, "ts": time.time(), "detail": detail[:200]}),
        ex=7 * 86400,
    )


async def mark_adapter_blocked(redis: Redis, adapter_id: str, reason: str) -> None:
    await redis.set(f"ops:adapter_blocked:{adapter_id}", reason[:200], ex=3600)


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


@dataclass
class Check:
    rule: str
    firing: bool
    value: Any
    threshold: Any
    note: str = ""


@dataclass
class OpsStatus:
    checks: list[Check] = field(default_factory=list)

    @property
    def firing(self) -> list[Check]:
        return [c for c in self.checks if c.firing]

    def as_dict(self) -> dict[str, Any]:
        return {
            "checks": [c.__dict__ for c in self.checks],
            "firing": [c.rule for c in self.firing],
        }


async def evaluate(session: AsyncSession, redis: Redis, now: float | None = None) -> OpsStatus:
    now = now or time.time()
    st = OpsStatus()
    minutes = [_minute(now) - i for i in range(1, WINDOW_MIN + 1)]  # last 5 complete minutes
    total = errors = 0
    lat: list[float] = []
    for m in minutes:
        h: dict[str, str] = await redis.hgetall(f"ops:req:{m}")  # type: ignore[misc]
        total += int(h.get("total", 0))
        errors += int(h.get("5xx", 0))
        vals: list[str] = await redis.lrange(f"ops:compare_ms:{m}", 0, -1)  # type: ignore[misc]
        lat += [float(x) for x in vals]
    ratio = errors / total if total else 0.0
    st.checks.append(
        Check(
            "api_5xx_rate",
            total >= MIN_REQUESTS and ratio > MAX_5XX_RATIO,
            round(ratio, 4),
            MAX_5XX_RATIO,
            f"{errors}/{total} requests in {WINDOW_MIN} min",
        )
    )
    p = p95(lat)
    st.checks.append(
        Check(
            "compare_p95_ms",
            len(lat) >= MIN_COMPARE_SAMPLES and p > MAX_COMPARE_P95_MS,
            p,
            MAX_COMPARE_P95_MS,
            f"{len(lat)} compares",
        )
    )
    depth = int(await redis.zcard(ARQ_QUEUE))
    st.checks.append(Check("queue_depth", depth > MAX_QUEUE_DEPTH, depth, MAX_QUEUE_DEPTH))
    blocked = [k.split(":", 2)[2] async for k in redis.scan_iter("ops:adapter_blocked:*")]
    st.checks.append(Check("adapter_circuit_open", bool(blocked), sorted(blocked), "none"))
    drift = int(
        await session.scalar(
            select(func.count())
            .select_from(FeeDriftAlert)
            .where(FeeDriftAlert.resolved_at.is_(None))
        )
        or 0
    )
    st.checks.append(Check("fee_drift_alerts", drift > 0, drift, 0))
    raw = await redis.get("ops:job:run_retention")
    ret: dict[str, Any] | None = json.loads(raw) if raw else None
    stale = ret is None or now - float(ret["ts"]) > RETENTION_MAX_AGE_S
    failed = ret is not None and not ret["ok"]
    st.checks.append(
        Check(
            "retention_job",
            failed or stale,
            ret,
            "ok within 26 h",
            "never ran" if ret is None else ("failed" if failed else ""),
        )
    )
    flags_off = list(
        await session.scalars(select(FeatureFlag.key).where(FeatureFlag.enabled.is_(False)))
    )
    st.checks.append(Check("flags_off", False, flags_off, "info"))
    return st


Poster = Callable[[str, dict[str, Any]], Awaitable[None]]


async def post_webhook(url: str, payload: dict[str, Any]) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(url, json=payload)


async def watchdog(
    session: AsyncSession,
    redis: Redis,
    webhook_url: str,
    *,
    now: float | None = None,
    poster: Poster = post_webhook,
) -> dict[str, Any]:
    now = now or time.time()
    st = await evaluate(session, redis, now)
    sent: list[str] = []
    for c in st.firing:
        # New alerts only: a rule re-alerts after the cooldown while it keeps firing.
        if not await redis.set(f"ops:alerted:{c.rule}", int(now), ex=ALERT_COOLDOWN_S, nx=True):
            continue
        text = (
            f"[AsliTotal] {c.rule} firing: value={c.value} threshold={c.threshold} {c.note}".strip()
        )
        log.error(text)
        if webhook_url:
            try:
                await poster(webhook_url, {"text": text})
            except Exception:  # noqa: BLE001 - alerting must not crash the worker
                log.warning("alert webhook failed", exc_info=True)
        sent.append(c.rule)
    return {**st.as_dict(), "sent": sent}
