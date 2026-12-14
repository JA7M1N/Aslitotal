import io
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.location.coverage import record_coverage
from app.location.import_pincodes import import_pincodes
from app.logging_filters import CoordinateScrubFilter, scrub_coordinates
from app.main import create_app
from app.redis_client import get_redis
from asli_core.domain import CoverageStatus, PlatformId

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "pincodes_sample.csv"
ADMIN = {"X-Admin-Token": "test-admin-token"}


async def _clear_cache() -> None:
    r = get_redis()
    keys = [k async for k in r.scan_iter("loc:*")]
    if keys:
        await r.delete(*keys)


@pytest.fixture
async def loaded(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with FIXTURE.open(newline="") as fh:
        report = await import_pincodes(db, fh)
    assert (report.imported, report.skipped) == (50, 0)
    await _clear_cache()
    return db


@pytest.fixture
async def client(
    loaded: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(get_settings(), "admin_api_token", "test-admin-token")
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield loaded

    app.dependency_overrides[get_session] = _session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await _clear_cache()


# --- import ------------------------------------------------------------------------------


async def test_import_assigns_clusters(loaded: AsyncSession) -> None:
    p = await loaded.get(m.Pincode, "560001")
    assert p is not None and p.city == "Bengaluru" and p.cluster_id == "tdr1v"
    assert (await loaded.execute(select(func.count()).select_from(m.Pincode))).scalar_one() == 50


async def test_import_skips_bad_rows_and_upserts(db: AsyncSession) -> None:
    csv_text = (
        "Pincode,City,State,Lat,Lng\n"
        "560001,Bengaluru,Karnataka,12.97,77.59\n"
        "012345,Bad,Pin,12.0,77.0\n"  # invalid pincode
        "560002,Bengaluru,Karnataka,abc,77.0\n"  # bad lat
        "560003,Somewhere,Abroad,51.5,-0.12\n"  # outside India
        "560001,Dup,Dup,12.0,77.0\n"  # duplicate in file
    )
    report = await import_pincodes(db, io.StringIO(csv_text))
    assert (report.imported, report.skipped) == (1, 4)
    report = await import_pincodes(
        db, io.StringIO("pincode,city,state,lat,lng\n560001,Bangalore,Karnataka,12.97,77.59\n")
    )
    p = await db.get(m.Pincode, "560001")
    await db.refresh(p)
    assert p is not None and p.city == "Bangalore"


async def test_import_rejects_wrong_header(db: AsyncSession) -> None:
    with pytest.raises(ValueError, match="missing columns: lat, lng"):
        await import_pincodes(db, io.StringIO("pincode,city,state\n560001,B,K\n"))


# --- resolve -----------------------------------------------------------------------------


async def test_resolve_returns_nearest(client: AsyncClient) -> None:
    # A point in Koramangala, a few hundred metres from the 560034 fixture row.
    r = await client.get("/v1/location/resolve", params={"lat": 12.9371, "lng": 77.6268})
    assert r.status_code == 200
    body = r.json()
    assert body["pincode"] == "560034"
    assert body["city"] == "Bengaluru"
    assert body["cluster_id"] == "tdr1w"
    assert body["distance_km"] < 1

    r = await client.get("/v1/location/resolve", params={"lat": 19.06, "lng": 72.83})
    assert r.json()["pincode"] == "400050"


async def test_resolve_far_from_everything_is_404(client: AsyncClient) -> None:
    r = await client.get("/v1/location/resolve", params={"lat": 26.9, "lng": 70.9})  # Thar desert
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "no_pincode_nearby", "message": "No known pincode within 100 km"}
    }


async def test_resolve_validates_range(client: AsyncClient) -> None:
    r = await client.get("/v1/location/resolve", params={"lat": 120, "lng": 77})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_resolve_uses_rounded_cache_key(client: AsyncClient) -> None:
    await client.get("/v1/location/resolve", params={"lat": 12.93712345, "lng": 77.62681234})
    keys = [k async for k in get_redis().scan_iter("loc:resolve:*")]
    assert keys == ["loc:resolve:12.937:77.627"]
    assert await get_redis().ttl(keys[0]) > 23 * 3600


async def test_resolve_never_logs_raw_coordinates(
    client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await client.get("/v1/location/resolve", params={"lat": 12.93712345, "lng": 77.62681234})
    # Server-side records only (httpx's own client-side request log is not the API's).
    text = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "12.937" in text  # rounded value is logged
    assert "12.9371" not in text and "77.6268" not in text


def test_scrub_filter_rounds_access_log_args() -> None:
    assert scrub_coordinates("GET /v1/location/resolve?lat=12.93712&lng=77.62681") == (
        "GET /v1/location/resolve?lat=12.937&lng=77.627"
    )
    rec = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s"',
        ("127.0.0.1", "GET", "/v1/location/resolve?lat=-12.345678&lng=77.1"),
        None,
    )
    assert CoordinateScrubFilter().filter(rec)
    assert rec.getMessage().endswith('lat=-12.346&lng=77.1"')


# --- pincode details ---------------------------------------------------------------------


async def test_pincode_details_unknown_platforms(client: AsyncClient) -> None:
    r = await client.get("/v1/location/pincodes/560034")
    assert r.status_code == 200
    body = r.json()
    assert body["city"] == "Bengaluru" and body["state"] == "Karnataka"
    assert len(body["platforms"]) == 8
    assert {p["status"] for p in body["platforms"]} == {"unknown"}


async def test_unknown_pincode_404(client: AsyncClient) -> None:
    r = await client.get("/v1/location/pincodes/999999")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "pincode_not_found"
    assert (await client.get("/v1/location/pincodes/12ab")).status_code == 422


async def test_pincode_details_cached_24h(client: AsyncClient, loaded: AsyncSession) -> None:
    await client.get("/v1/location/pincodes/560001")
    assert await get_redis().ttl("loc:pincode:560001") > 23 * 3600
    # Served from cache even if the row changes underneath.
    p = await loaded.get(m.Pincode, "560001")
    assert p is not None
    p.city = "Changed"
    await loaded.flush()
    r = await client.get("/v1/location/pincodes/560001")
    assert r.json()["city"] == "Bengaluru"


# --- coverage ----------------------------------------------------------------------------


async def test_coverage_requires_admin(client: AsyncClient) -> None:
    body = {"rows": [{"platform_id": "zepto", "pincode": "560034", "status": "serviceable"}]}
    r = await client.post("/v1/location/coverage", json=body)
    assert r.status_code == 401
    r = await client.post("/v1/location/coverage", json=body, headers={"X-Admin-Token": "nope"})
    assert r.status_code == 401


async def test_coverage_upsert_idempotent(client: AsyncClient, loaded: AsyncSession) -> None:
    body = {
        "rows": [
            {"platform_id": "zepto", "pincode": "560034", "status": "serviceable"},
            {"platform_id": "dmart_ready", "pincode": "560034", "status": "unserviceable"},
        ]
    }
    for _ in range(2):
        r = await client.post("/v1/location/coverage", json=body, headers=ADMIN)
        assert r.status_code == 200 and r.json() == {"upserted": 2}
    n = (await loaded.execute(select(func.count()).select_from(m.PlatformCoverage))).scalar_one()
    assert n == 2

    details = (await client.get("/v1/location/pincodes/560034")).json()
    status = {p["platform_id"]: p["status"] for p in details["platforms"]}
    assert status["zepto"] == "serviceable"
    assert status["dmart_ready"] == "unserviceable"
    assert status["blinkit"] == "unknown"


async def test_coverage_rejects_unknown_pincode(client: AsyncClient) -> None:
    body = {"rows": [{"platform_id": "zepto", "pincode": "999999", "status": "serviceable"}]}
    r = await client.post("/v1/location/coverage", json=body, headers=ADMIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_pincodes"


async def test_record_coverage_keeps_newest(loaded: AsyncSession) -> None:
    now = datetime.now(UTC)
    await record_coverage(
        loaded, PlatformId.BLINKIT, "560034", CoverageStatus.SERVICEABLE, "contributed", now
    )
    await record_coverage(
        loaded,
        PlatformId.BLINKIT,
        "560034",
        CoverageStatus.UNSERVICEABLE,
        "contributed",
        now - timedelta(hours=1),
    )
    row = await loaded.get(m.PlatformCoverage, (PlatformId.BLINKIT, "560034"))
    assert row is not None
    await loaded.refresh(row)
    assert row.status is CoverageStatus.SERVICEABLE


async def test_openapi_lists_location_endpoints(client: AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert {
        "/v1/location/resolve",
        "/v1/location/pincodes/{pincode}",
        "/v1/location/coverage",
    } <= set(paths)
