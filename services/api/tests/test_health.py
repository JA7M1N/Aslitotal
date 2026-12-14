from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.routers import health


async def _get(app_) -> dict:  # type: ignore[no-untyped-def,type-arg]
    async with AsyncClient(transport=ASGITransport(app=app_), base_url="http://t") as c:
        r = await c.get("/v1/health")
        assert r.status_code == 200
        return r.json()  # type: ignore[no-any-return]


async def test_health_ok_against_real_services() -> None:
    body = await _get(create_app())
    assert body == {"status": "ok", "db": True, "redis": True}


async def test_health_degraded_when_db_down(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def down() -> bool:
        return False

    monkeypatch.setattr(health, "check_db", down)
    body = await _get(create_app())
    assert body["status"] == "degraded"
    assert body["db"] is False
