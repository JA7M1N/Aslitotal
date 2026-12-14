import asyncio
from datetime import UTC, datetime

import pytest

from asli_core.domain import PlatformId
from asli_core.sources import (
    AdapterBlocked,
    AdapterRunner,
    CircuitOpen,
    ComplianceFlags,
    RateLimited,
    SourceCapabilities,
    SourceItem,
)
from asli_core.sources.runner import InMemoryTokenBucket, kill_switch_from_env

P = PlatformId.ZEPTO


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.t += s


class FakeAdapter:
    capabilities = SourceCapabilities(search=True, item=True, coverage=False, fees=False)

    def __init__(self, adapter_id: str, fail_times: int = 0, hang: bool = False) -> None:
        self.adapter_id = adapter_id
        self.fail_times = fail_times
        self.hang = hang
        self.calls = 0

    def _item(self) -> SourceItem:
        return SourceItem(
            platform_id=P,
            platform_ref="r1",
            title="t",
            pack_desc=None,
            price_paise=100,
            in_stock=True,
            ean=None,
            observed_at=datetime.now(UTC),
            confidence=0.9,
        )

    async def search(self, *a: object) -> list[SourceItem]:
        self.calls += 1
        if self.hang:
            await asyncio.sleep(10)
        if self.calls <= self.fail_times:
            raise RuntimeError("upstream 500")
        return [self._item()]

    async def get_item(self, *a: object) -> SourceItem | None:
        self.calls += 1
        return self._item()


def flags(adapter_id: str, **kw: object) -> ComplianceFlags:
    base: dict[str, object] = {
        "adapter_id": adapter_id,
        "tos_reviewed": True,
        "legal_opinion_ref": "LO-1",
        "max_rps": 100.0,
        "allowed_uses": {"consumer", "b2b"},
        "enabled": True,
    }
    base.update(kw)
    return ComplianceFlags.model_validate(base)


def make_runner(
    adapter: FakeAdapter,
    f: ComplianceFlags | None,
    clock: FakeClock | None = None,
    **kw: object,
) -> AdapterRunner:
    clock = clock or FakeClock()

    async def loader(_: str) -> ComplianceFlags | None:
        return f

    return AdapterRunner(
        {adapter.adapter_id: adapter},
        loader,
        InMemoryTokenBucket(clock),
        clock=clock,
        sleep=clock.sleep,
        kill_switch=kw.pop("kill_switch", False),  # type: ignore[arg-type]
        **kw,  # type: ignore[arg-type]
    )


async def search(r: AdapterRunner, adapter_id: str, use: str = "consumer") -> list[SourceItem]:
    return await r.search(adapter_id, P, "milk", "560034", 12.9, 77.6, use=use)  # type: ignore[arg-type]


async def test_happy_path_counts_metrics() -> None:
    a = FakeAdapter("licensed_provider")
    r = make_runner(a, flags("licensed_provider"))
    assert len(await search(r, "licensed_provider")) == 1
    assert await r.get_item("licensed_provider", P, "r1", "560034", 1, 1, use="consumer")
    assert r.metrics[("licensed_provider", "search", "ok")] == 1
    assert r.metrics[("licensed_provider", "get_item", "ok")] == 1


@pytest.mark.parametrize(
    ("f", "use", "reason"),
    [
        (flags("licensed_provider", enabled=False), "consumer", "disabled"),
        (flags("licensed_provider", tos_reviewed=False), "consumer", "tos_not_reviewed"),
        (flags("licensed_provider", allowed_uses={"consumer"}), "b2b", "use_not_allowed:b2b"),
        (None, "consumer", "no_flags"),
    ],
)
async def test_runner_blocks(f: ComplianceFlags | None, use: str, reason: str) -> None:
    a = FakeAdapter("licensed_provider")
    r = make_runner(a, f)
    with pytest.raises(AdapterBlocked) as exc:
        await search(r, "licensed_provider", use)
    assert exc.value.reason == reason
    assert "blocked by compliance flags" in str(exc.value)
    assert a.calls == 0
    assert r.metrics[("licensed_provider", "check", "blocked")] == 1


async def test_unknown_adapter_blocked() -> None:
    r = make_runner(FakeAdapter("mock"), flags("mock"))
    with pytest.raises(AdapterBlocked, match="unknown_adapter"):
        await search(r, "scraper")


async def test_mock_exception_only_outside_production() -> None:
    unreviewed = flags("mock", tos_reviewed=False)
    assert await search(make_runner(FakeAdapter("mock"), unreviewed, environment="local"), "mock")
    with pytest.raises(AdapterBlocked, match="tos_not_reviewed"):
        await search(make_runner(FakeAdapter("mock"), unreviewed, environment="production"), "mock")
    # `enabled=false` blocks the mock everywhere: it is the off switch.
    off = flags("mock", enabled=False)
    with pytest.raises(AdapterBlocked, match="disabled"):
        await search(make_runner(FakeAdapter("mock"), off, environment="local"), "mock")
    # allowed_uses still applies to mock everywhere
    consumer_only = flags("mock", allowed_uses={"consumer"})
    with pytest.raises(AdapterBlocked, match="use_not_allowed"):
        await search(make_runner(FakeAdapter("mock"), consumer_only), "mock", "b2b")


async def test_kill_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    a = FakeAdapter("mock")
    with pytest.raises(AdapterBlocked, match="kill_switch"):
        await search(make_runner(a, flags("mock"), kill_switch=True), "mock")
    monkeypatch.setenv("SOURCES_KILL_SWITCH", "1")
    assert kill_switch_from_env()
    r = make_runner(a, flags("mock"), kill_switch=None)
    with pytest.raises(AdapterBlocked, match="kill_switch"):
        await search(r, "mock")
    monkeypatch.setenv("SOURCES_KILL_SWITCH", "0")
    assert await search(r, "mock")


async def test_rate_limiter_caps_calls() -> None:
    clock = FakeClock()
    a = FakeAdapter("licensed_provider")
    r = make_runner(a, flags("licensed_provider", max_rps=2.0), clock)
    start = clock.t
    for _ in range(10):
        await search(r, "licensed_provider")
    # burst of 2, then 2/s: 10 calls need >= 4 s of simulated waiting
    assert clock.t - start >= 4.0 - 1e-9
    assert a.calls == 10


async def test_rate_limit_wait_too_long_raises() -> None:
    clock = FakeClock()
    r = make_runner(
        FakeAdapter("licensed_provider"),
        flags("licensed_provider", max_rps=0.01),
        clock,
        max_rate_wait_s=5.0,
    )
    await search(r, "licensed_provider")  # uses the single burst token
    with pytest.raises(RateLimited):
        await search(r, "licensed_provider")


async def test_retries_with_backoff_then_success() -> None:
    clock = FakeClock()
    a = FakeAdapter("licensed_provider", fail_times=2)
    r = make_runner(a, flags("licensed_provider"), clock, backoff_base_s=1.0)
    t0 = clock.t
    assert await search(r, "licensed_provider")
    assert a.calls == 3
    assert clock.t - t0 >= 3.0  # 1 s + 2 s backoff
    assert r.metrics[("licensed_provider", "search", "error")] == 2


async def test_gives_up_after_two_retries() -> None:
    a = FakeAdapter("licensed_provider", fail_times=99)
    r = make_runner(a, flags("licensed_provider"))
    with pytest.raises(RuntimeError):
        await search(r, "licensed_provider")
    assert a.calls == 3


async def test_timeout_counts_as_failure() -> None:
    a = FakeAdapter("licensed_provider", hang=True)
    r = make_runner(a, flags("licensed_provider"), timeout_s=0.01, max_retries=0)
    with pytest.raises(TimeoutError):
        await search(r, "licensed_provider")


async def test_circuit_breaker_opens_and_recovers() -> None:
    clock = FakeClock()
    a = FakeAdapter("licensed_provider", fail_times=5)
    r = make_runner(a, flags("licensed_provider"), clock, max_retries=0)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            await search(r, "licensed_provider")
    assert r.circuit_open("licensed_provider")
    with pytest.raises(CircuitOpen):
        await search(r, "licensed_provider")
    assert a.calls == 5  # no call while open
    clock.t += 601
    assert not r.circuit_open("licensed_provider")
    assert await search(r, "licensed_provider")  # half-open probe succeeds and closes
