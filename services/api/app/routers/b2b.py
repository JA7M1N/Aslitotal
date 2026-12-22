"""B2B price-intelligence API (/b2b/v1). API-key auth; aggregated cells only, no user data."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.b2b.access import Caller, meter
from app.b2b.aggregate import IST
from app.b2b.plans import limits_dict
from app.b2b.query import (
    cell_out,
    clusters_for,
    date_window,
    read_cells,
    split_csv,
    valid_pincodes,
    valid_platforms,
    valid_uuids,
)
from app.catalog.service import search_products
from app.config import get_settings
from app.db.models import B2BExport, B2BUsage, B2BWatchlist, FeeIndexMonthly, Product
from app.db.session import get_session
from app.errors import ApiError
from app.jobs import JobQueue, get_job_queue
from app.storage import ObjectStore, get_store
from asli_core.domain import PlatformId

router = APIRouter(prefix="/b2b/v1", tags=["b2b"])
Session = Annotated[AsyncSession, Depends(get_session)]

B2B_DESCRIPTION = (
    "Aggregated, consented pincode-cluster price, availability and fee data for brands. "
    "Authenticate with the X-API-Key header. Values are daily aggregates per product, platform "
    "and pincode cluster; cells built from fewer than 5 distinct contributors are returned with "
    "suppressed=true and no values. No endpoint returns personal data or user identifiers. "
    "Not affiliated with any platform."
)


def _today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


async def _scope(
    session: AsyncSession,
    caller: Caller,
    watchlist_id: str | None,
    product_ids: str | None,
    pincodes: str | None,
) -> tuple[list[str], list[str], dict[str, str]]:
    if watchlist_id:
        wl = await session.get(B2BWatchlist, watchlist_id)
        if wl is None or str(wl.org_id) != caller.org_id:
            raise ApiError(404, "not_found", "watchlist not found")
        pids, pins = [str(p) for p in wl.product_ids], list(wl.pincodes)
    else:
        pids = valid_uuids(split_csv(product_ids))
        pins = valid_pincodes(split_csv(pincodes))
    if not pids:
        raise ApiError(422, "product_ids_required", "give product_ids or a watchlist_id")
    if len(pids) > caller.limits.products_per_watchlist:
        raise ApiError(
            403,
            "plan_limit",
            f"your plan allows {caller.limits.products_per_watchlist} products per request",
        )
    if len(pins) > caller.limits.pincodes_per_watchlist:
        raise ApiError(
            403,
            "plan_limit",
            f"your plan allows {caller.limits.pincodes_per_watchlist} pincodes per request",
        )
    mapping = await clusters_for(session, pins)
    return pids, sorted(set(mapping.values())), mapping


class MeOut(BaseModel):
    org_id: str
    org_name: str
    plan: str
    limits: dict[str, int]
    requests_today: int


@router.get("/me", response_model=MeOut)
async def me(caller: Caller, session: Session) -> MeOut:
    today = datetime.combine(datetime.now(UTC).date(), time(0), UTC)
    used = await session.scalar(
        select(func.count())
        .select_from(B2BUsage)
        .where(B2BUsage.org_id == caller.org_id, B2BUsage.ts >= today)
    )
    await meter(session, caller, "me", 1)
    return MeOut(
        org_id=caller.org_id,
        org_name=caller.org_name,
        plan=caller.plan,
        limits=limits_dict(caller.plan),
        requests_today=int(used or 0) + 1,
    )


@router.get("/products")
async def products(
    caller: Caller, session: Session, q: Annotated[str, Query(min_length=2)]
) -> dict[str, Any]:
    """Catalogue search for the watchlist builder (public product facts only)."""
    rows = await search_products(session, q, 20)
    out = [_product_out(p) for p in rows]
    await meter(session, caller, "products", len(out))
    return {"products": out}


def _product_out(p: Product) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "brand": p.brand,
        "name": p.name,
        "variant": p.variant,
        "net_qty": float(p.net_qty),
        "unit": p.unit.value,
        "pack_count": p.pack_count,
        "category": p.category,
    }


async def product_facts(session: AsyncSession, ids: list[str]) -> dict[str, dict[str, Any]]:
    rows = await session.scalars(select(Product).where(Product.id.in_(ids)))
    return {str(p.id): _product_out(p) for p in rows}


@router.get("/openapi.json", include_in_schema=False)
async def b2b_openapi(request: Request) -> dict[str, Any]:
    """OpenAPI document for the B2B API only (no key needed to read the contract)."""
    full = request.app.openapi()
    paths = {k: v for k, v in full["paths"].items() if k.startswith("/b2b/v1/")}
    schemas = full.get("components", {}).get("schemas", {})
    keep: dict[str, Any] = {}
    stack = [paths]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[1]
                if name not in keep and name in schemas:
                    keep[name] = schemas[name]
                    stack.append(schemas[name])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return {
        "openapi": full["openapi"],
        "info": {
            "title": "AsliTotal B2B price-intelligence API",
            "version": "1.0.0",
            "description": B2B_DESCRIPTION,
        },
        "paths": paths,
        "components": {
            "schemas": dict(sorted(keep.items())),
            "securitySchemes": {"ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}},
        },
        "security": [{"ApiKey": []}],
    }


@router.get("/prices")
async def prices(
    caller: Caller,
    session: Session,
    product_ids: str | None = None,
    pincodes: str | None = None,
    watchlist_id: str | None = None,
    platforms: str | None = None,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> dict[str, Any]:
    """Daily aggregated price cells (median, min, 30-day low, discount, fee load)."""
    caller.require("prices")
    pids, clusters, mapping = await _scope(session, caller, watchlist_id, product_ids, pincodes)
    start, end = date_window(caller.limits, frm, to, _today())
    cells = await read_cells(
        session, pids, clusters, start, end, valid_platforms(split_csv(platforms))
    )
    out = [cell_out(c) for c in cells]
    await meter(session, caller, "prices", len(out))
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "pincode_clusters": mapping,
        "products": await product_facts(session, pids),
        "cells": out,
        "suppressed_cells": sum(1 for c in out if c["suppressed"]),
    }


@router.get("/availability")
async def availability(
    caller: Caller,
    session: Session,
    product_ids: str | None = None,
    pincodes: str | None = None,
    watchlist_id: str | None = None,
    platforms: str | None = None,
    frm: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> dict[str, Any]:
    """In-stock rate per cell and day; `stockout` marks days under 50% in stock."""
    caller.require("availability")
    pids, clusters, mapping = await _scope(session, caller, watchlist_id, product_ids, pincodes)
    start, end = date_window(caller.limits, frm, to, _today())
    cells = await read_cells(
        session, pids, clusters, start, end, valid_platforms(split_csv(platforms))
    )
    out = [
        {
            "product_id": str(c.product_id),
            "platform_id": c.platform_id.value,
            "cluster_id": c.cluster_id,
            "day": c.day.isoformat(),
            "suppressed": c.suppressed,
            "in_stock_rate": None if c.suppressed else c.in_stock_rate,
            "stockout": None if c.suppressed or c.in_stock_rate is None else c.in_stock_rate < 0.5,
        }
        for c in cells
    ]
    await meter(session, caller, "availability", len(out))
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "pincode_clusters": mapping,
        "cells": out,
    }


def fee_index_rows(rows: list[FeeIndexMonthly]) -> list[dict[str, Any]]:
    return [
        {
            "platform_id": r.platform_id.value,
            "city": r.city,
            "month": r.month,
            "orders": r.orders,
            "avg_fees_paise": r.avg_fees_paise,
            "fee_type_share": r.fee_type_share,
            "avg_fee_by_type_paise": r.avg_fee_by_type_paise,
        }
        for r in rows
    ]


@router.get("/fee-index")
async def fee_index(
    caller: Caller, session: Session, city: str | None = None, month: str | None = None
) -> dict[str, Any]:
    caller.require("fee_index")
    q = select(FeeIndexMonthly)
    if city:
        q = q.where(func.lower(FeeIndexMonthly.city) == city.lower())
    if month:
        q = q.where(FeeIndexMonthly.month == month)
    rows = list(await session.scalars(q.order_by(FeeIndexMonthly.month.desc()).limit(500)))
    out = fee_index_rows(rows)
    await meter(session, caller, "fee-index", len(out))
    return {"rows": out}


class WatchlistIn(BaseModel):
    name: str = Field(default="Watchlist", min_length=1, max_length=120)
    product_ids: list[str] = Field(min_length=1)
    pincodes: list[str] = Field(min_length=1)


def _wl_out(w: B2BWatchlist) -> dict[str, Any]:
    return {
        "id": str(w.id),
        "name": w.name,
        "product_ids": [str(p) for p in w.product_ids],
        "pincodes": list(w.pincodes),
    }


@router.get("/watchlists")
async def list_watchlists(caller: Caller, session: Session) -> dict[str, Any]:
    caller.require("watchlists")
    rows = await session.scalars(
        select(B2BWatchlist).where(B2BWatchlist.org_id == caller.org_id).order_by(B2BWatchlist.name)
    )
    out = [_wl_out(w) for w in rows]
    await meter(session, caller, "watchlists", len(out))
    return {"watchlists": out}


@router.post("/watchlists", status_code=201)
async def create_watchlist(body: WatchlistIn, caller: Caller, session: Session) -> dict[str, Any]:
    caller.require("watchlists")
    lim = caller.limits
    n = await session.scalar(
        select(func.count()).select_from(B2BWatchlist).where(B2BWatchlist.org_id == caller.org_id)
    )
    if (n or 0) >= lim.watchlists:
        raise ApiError(403, "plan_limit", f"your plan allows {lim.watchlists} watchlists")
    if len(set(body.product_ids)) > lim.products_per_watchlist:
        raise ApiError(
            403, "plan_limit", f"max {lim.products_per_watchlist} products per watchlist"
        )
    if len(set(body.pincodes)) > lim.pincodes_per_watchlist:
        raise ApiError(
            403, "plan_limit", f"max {lim.pincodes_per_watchlist} pincodes per watchlist"
        )
    valid_uuids(body.product_ids)
    valid_pincodes(body.pincodes)
    mapping = await clusters_for(session, body.pincodes)
    unknown = sorted(set(body.pincodes) - set(mapping))
    if unknown:
        raise ApiError(422, "unknown_pincode", f"not supported yet: {', '.join(unknown)}")
    known = set(
        str(p)
        for p in await session.scalars(select(Product.id).where(Product.id.in_(body.product_ids)))
    )
    missing = sorted(set(body.product_ids) - known)
    if missing:
        raise ApiError(422, "unknown_product", f"unknown product ids: {', '.join(missing)}")
    w = B2BWatchlist(
        org_id=caller.org_id,
        name=body.name,
        product_ids=sorted(set(body.product_ids)),
        pincodes=sorted(set(body.pincodes)),
    )
    session.add(w)
    await session.flush()
    out = _wl_out(w)
    await meter(session, caller, "watchlists.create", 1)
    return out


@router.delete("/watchlists/{watchlist_id}", status_code=204)
async def delete_watchlist(watchlist_id: str, caller: Caller, session: Session) -> None:
    caller.require("watchlists")
    w = await session.get(B2BWatchlist, watchlist_id)
    if w is None or str(w.org_id) != caller.org_id:
        raise ApiError(404, "not_found", "watchlist not found")
    await session.delete(w)
    await meter(session, caller, "watchlists.delete", 1)


class ExportIn(BaseModel):
    watchlist_id: str | None = None
    product_ids: list[str] = []
    pincodes: list[str] = []
    platforms: list[PlatformId] = []
    frm: date | None = Field(default=None, alias="from")
    to: date | None = None


@router.post("/exports", status_code=202)
async def create_export(
    body: ExportIn,
    caller: Caller,
    session: Session,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> dict[str, Any]:
    caller.require("exports")
    today = datetime.combine(datetime.now(UTC).date(), time(0), UTC)
    n = await session.scalar(
        select(func.count())
        .select_from(B2BExport)
        .where(B2BExport.org_id == caller.org_id, B2BExport.created_at >= today)
    )
    if (n or 0) >= caller.limits.exports_per_day:
        raise ApiError(
            403, "plan_limit", f"your plan allows {caller.limits.exports_per_day} exports a day"
        )
    pids, clusters, _ = await _scope(
        session,
        caller,
        body.watchlist_id,
        ",".join(body.product_ids),
        ",".join(body.pincodes),
    )
    start, end = date_window(caller.limits, body.frm, body.to, _today())
    exp = B2BExport(
        org_id=caller.org_id,
        status="queued",
        params={
            "product_ids": pids,
            "clusters": clusters,
            "platforms": [p.value for p in body.platforms],
            "from": start.isoformat(),
            "to": end.isoformat(),
        },
    )
    session.add(exp)
    await session.flush()
    export_id = str(exp.id)
    await meter(session, caller, "exports.create", 1)
    await queue.enqueue("build_b2b_export", export_id)
    return {"export_id": export_id, "status": "queued"}


@router.get("/exports/{export_id}")
async def get_export(
    export_id: str,
    caller: Caller,
    session: Session,
    store: Annotated[ObjectStore, Depends(get_store)],
) -> dict[str, Any]:
    caller.require("exports")
    exp = await session.get(B2BExport, export_id)
    if exp is None or str(exp.org_id) != caller.org_id:
        raise ApiError(404, "not_found", "export not found")
    out: dict[str, Any] = {
        "export_id": str(exp.id),
        "status": exp.status,
        "row_count": exp.row_count,
        "created_at": exp.created_at.isoformat(),
        "error": exp.error,
        "download_url": None,
    }
    if exp.status == "done" and exp.object_key:
        out["download_url"] = store.presign_get(
            exp.object_key, get_settings().upload_url_ttl_seconds
        )
    await meter(session, caller, "exports.get", 1)
    return out
