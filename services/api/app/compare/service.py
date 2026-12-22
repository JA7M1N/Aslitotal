"""POST /v1/compare: resolve the cart, gather prices and fee rules, run the optimiser,
persist the quote and shape the response."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate import sponsored
from app.catalog.service import USABLE_MATCH, latest_platform_prices
from app.compare.accuracy import option_badge, platform_badges
from app.config import get_settings
from app.db.models import (
    Cart,
    CartItem,
    Pincode,
    Platform,
    PlatformCoverage,
    PlatformListing,
    Product,
    Quote,
    QuoteOption,
)
from app.db.repo.prices import latest_prices
from app.errors import ApiError
from app.fees.store import FEES_EPOCH_KEY, get_active_rule_set
from app.jobs import JobQueue
from app.matching.service import to_ref
from asli_core.domain import CoverageStatus, PlatformId, QuoteOptionKind
from asli_core.domain.normalise import unit_price_paise
from asli_core.fees import RuleSet
from asli_core.matching.substitutes import rank_substitutes
from asli_core.optimiser import (
    CartLine,
    CompareContext,
    CompareResult,
    Option,
    PriceQuote,
    SubstituteQuote,
    compare,
)

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
AFFILIATE_DISCLOSURE = (
    "We may earn a commission if you order via our links. This never changes the ranking."
)
DISCLAIMER = (
    "Estimated totals. Fees vary by time, weather and account. Not affiliated with any platform."
)
MAX_AGE_MINUTES = 180
SUBSTITUTES_PER_LINE = 3
SUBSTITUTE_QTY_TOLERANCE = (Decimal("0.8"), Decimal("1.25"))
CACHE_PREFIX = "compare:v1"
REFRESH_DEDUPE_SECONDS = 600


def _qty(p: Product) -> str:
    q, unit = p.net_qty, p.unit.value
    if unit == "g" and q >= 1000:
        q, unit = q / 1000, "kg"
    elif unit == "ml" and q >= 1000:
        q, unit = q / 1000, "L"
    num = f"{q.normalize():f}"
    return f"{p.pack_count} x {num} {unit}" if p.pack_count > 1 else f"{num} {unit}"


def product_title(p: Product) -> str:
    return f"{p.brand} {p.name} {_qty(p)}"


@dataclass(frozen=True)
class CompareRequest:
    items: list[tuple[str, int]]  # (product_id, qty)
    pincode: str
    local_time: time | None = None
    rain: bool | None = None
    include_split: bool = True
    cart_id: str | None = None


async def resolve_items(
    session: AsyncSession, user_id: str, cart_id: str | None, items: list[tuple[str, int]] | None
) -> list[tuple[str, int]]:
    if cart_id is not None:
        cart = await session.scalar(select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id))
        if cart is None:
            raise ApiError(404, "not_found", "cart not found")
        rows = (
            await session.execute(select(CartItem).where(CartItem.cart_id == cart_id))
        ).scalars()
        return [(str(r.product_id), r.qty) for r in rows]
    merged: dict[str, int] = {}
    for pid, qty in items or []:
        merged[pid] = merged.get(pid, 0) + qty
    return list(merged.items())


def _cache_key(
    req: CompareRequest, local_time: time, memberships: frozenset[str], fees_epoch: str = "0"
) -> str:
    bucket = (local_time.hour * 60 + local_time.minute) // 15
    raw = json.dumps(
        {
            "fees_epoch": fees_epoch,  # bumped on every fee rule publish/rollback
            "items": sorted(req.items),
            "pincode": req.pincode,
            "bucket": bucket,
            "memberships": sorted(memberships),
            "rain": req.rain,
            "split": req.include_split,
        },
        sort_keys=True,
    )
    return f"{CACHE_PREFIX}:{hashlib.sha256(raw.encode()).hexdigest()}"


async def _platforms_for(session: AsyncSession, pincode: str) -> list[str]:
    """Active platforms whose coverage here is serviceable or unknown (no row = unknown)."""
    active = set((await session.execute(select(Platform.id).where(Platform.active))).scalars())
    blocked = set(
        (
            await session.execute(
                select(PlatformCoverage.platform_id).where(
                    PlatformCoverage.pincode == pincode,
                    PlatformCoverage.status == CoverageStatus.UNSERVICEABLE,
                )
            )
        ).scalars()
    )
    return sorted(p.value for p in active - blocked)


async def _rule_sets(
    session: AsyncSession, redis: Redis | None, platforms: list[str], pin: Pincode, at: datetime
) -> dict[str, RuleSet]:
    out = {}
    for p in platforms:
        rs = await get_active_rule_set(session, PlatformId(p), pin.pincode, pin.city, at, redis)
        if rs is not None:
            out[p] = rs
    return out


async def _substitutes(
    session: AsyncSession,
    products: dict[str, Product],
    need: set[tuple[str, str]],
    pincode: str,
    seen: dict[str, Product],
) -> dict[tuple[str, str], list[SubstituteQuote]]:
    """Comparable items (same category and unit, similar pack size) for (product, platform)
    pairs without a usable price. Two queries in total. Candidate products go into `seen`."""
    if not need:
        return {}
    cats = {products[pid].category for pid, _ in need if products[pid].category}
    plats = {pl for _, pl in need}
    if not cats:
        return {}
    rows = (
        await session.execute(
            select(PlatformListing, Product)
            .join(Product, Product.id == PlatformListing.product_id)
            .where(
                PlatformListing.platform_id.in_(plats),
                PlatformListing.match_status.in_(USABLE_MATCH),
                Product.category.in_(cats),
            )
        )
    ).all()
    obs = await latest_prices(session, [li.id for li, _ in rows], pincode)
    by_pc: dict[tuple[str, str], dict[str, tuple[Product, Any]]] = {}
    for li, p in rows:
        o = obs.get(li.id)
        if o is None or not o.in_stock:
            continue
        slot = by_pc.setdefault((li.platform_id.value, p.category or ""), {})
        if str(p.id) not in slot or o.price_paise < slot[str(p.id)][1].price_paise:
            slot[str(p.id)] = (p, o)
    lo, hi = SUBSTITUTE_QTY_TOLERANCE
    out: dict[tuple[str, str], list[SubstituteQuote]] = {}
    for pid, platform in need:
        orig = products[pid]
        total = orig.net_qty * orig.pack_count
        cands = [
            (p, o)
            for p, o in by_pc.get((platform, orig.category or ""), {}).values()
            if lo <= (p.net_qty * p.pack_count) / total <= hi
        ]
        obs_by = {str(p.id): (p, o) for p, o in cands}
        seen.update({pid_: p for pid_, (p, _) in obs_by.items()})
        ranked = rank_substitutes(
            to_ref(orig), [(to_ref(p), o.price_paise) for p, o in cands], SUBSTITUTES_PER_LINE
        )
        out[(pid, platform)] = [
            SubstituteQuote(
                product_id=s.product.id,
                title=product_title(obs_by[s.product.id][0]),
                quote=PriceQuote(
                    price_paise=s.price_paise,
                    observed_at=obs_by[s.product.id][1].observed_at,
                    confidence=obs_by[s.product.id][1].confidence,
                    listing_id=str(obs_by[s.product.id][1].listing_id),
                ),
            )
            for s in ranked
        ]
    return out


async def _maybe_refresh(
    redis: Redis | None,
    queue: JobQueue | None,
    pin: Pincode,
    stale: bool,
) -> bool:
    """Enqueue a golden-price refresh for the cluster without blocking the compare."""
    if not stale or queue is None or not pin.cluster_id:
        return False
    s = get_settings()

    async def _go() -> bool:
        if redis is not None:
            key = f"compare:refresh:{pin.cluster_id}"
            if not await redis.set(key, "1", nx=True, ex=REFRESH_DEDUPE_SECONDS):
                return False
        await queue.enqueue("refresh_golden_prices", pin.cluster_id)
        return True

    try:
        return await asyncio.wait_for(_go(), timeout=s.compare_refresh_wait_seconds)
    except Exception:  # never fail a compare because the queue is slow or down
        log.warning("could not enqueue price refresh for %s", pin.cluster_id, exc_info=True)
        return False


def unit_basis(p: Product) -> str:
    return "per 1 pc" if p.unit.value == "pcs" else f"per 100 {p.unit.value}"


def _lines(
    o: Option, titles: dict[str, str], sub_products: dict[str, Product]
) -> list[dict[str, Any]]:
    """Priced lines per platform (what to add in each app); missing lines are not here."""
    out = []
    for platform in o.platforms:
        pc = o.pricing.get(platform)
        if pc is None:
            continue
        wanted = set(o.assignment.get(platform, [])) if o.kind == "split" else None
        for line in pc.lines:
            if wanted is not None and line.product_id not in wanted:
                continue
            sub = sub_products.get(line.substitute_product_id or "")
            out.append(
                {
                    "platform_id": platform,
                    "product_id": line.product_id,
                    "title": titles.get(line.product_id, line.product_id),
                    "qty": line.qty,
                    "unit_price_paise": line.unit_price_paise,
                    "line_total_paise": line.line_total_paise,
                    "substitute_product_id": line.substitute_product_id,
                    "substitute_title": line.substitute_title,
                    "substitute_unit_price_paise": (
                        unit_price_paise(
                            line.unit_price_paise, sub.net_qty, sub.unit, sub.pack_count
                        )
                        if sub is not None
                        else None
                    ),
                    "substitute_unit_basis": unit_basis(sub) if sub is not None else None,
                }
            )
    return out


def _option_payload(
    o: Option, titles: dict[str, str], sub_products: dict[str, Product] | None = None
) -> dict[str, Any]:
    lines = _lines(o, titles, sub_products or {})
    fee_lines = [
        {
            "platform_id": platform,
            "fee_id": line.fee_id,
            "label": line.label,
            "min": line.min,
            "expected": line.expected,
            "max": line.max,
            "assumed": line.assumed,
            "reason": line.reason,
        }
        for platform, fees in sorted(o.fees.items())
        for line in fees.lines
        if line.max > 0
    ]
    substituted = [
        {
            "product_id": x["product_id"],
            "title": x["title"],
            "platform_id": x["platform_id"],
            "substitute_product_id": x["substitute_product_id"],
            "substitute_title": x["substitute_title"],
            "substitute_unit_price_paise": x["substitute_unit_price_paise"],
            "substitute_unit_basis": x["substitute_unit_basis"],
        }
        for x in lines
        if x["substitute_product_id"]
    ]
    return {
        "kind": o.kind,
        "platforms": o.platforms,
        "rank": o.rank,
        "excluded_reason": o.excluded_reason,
        "subtotal_paise": o.subtotal_paise,
        "fee_lines": fee_lines,
        "missing_penalty_paise": o.penalty_paise,
        "total_min": o.total_min,
        "total_expected": o.total_expected,
        "total_max": o.total_max,
        "confidence": round(o.confidence, 4),
        "last_observed_at": o.last_observed_at.isoformat() if o.last_observed_at else None,
        "missing": [{"product_id": p, "title": titles.get(p, p)} for p in o.missing],
        "substituted": substituted,
        "assignment": o.assignment if o.kind == "split" else {},
        "lines": lines,
        "nudges": o.nudges,
        "explanation": o.explanation,
        "rule_versions": o.rule_versions,
        "rule_set_ids": sorted(
            {f.rule_set_id for f in o.fees.values() if f.rule_set_id is not None}
        ),
    }


@dataclass
class Computed:
    options: list[dict[str, Any]]
    explanation: list[str]
    rule_versions: list[str]
    platforms: list[str]
    refresh_enqueued: bool


async def _compute(
    session: AsyncSession,
    redis: Redis | None,
    queue: JobQueue | None,
    req: CompareRequest,
    pin: Pincode,
    products: dict[str, Product],
    ctx: CompareContext,
    exclude_platforms: frozenset[str] = frozenset(),
) -> Computed:
    platforms = [
        p for p in await _platforms_for(session, pin.pincode) if p not in exclude_platforms
    ]
    rule_sets = await _rule_sets(session, redis, platforms, pin, ctx.at)
    prices = await latest_platform_prices(session, list(products.values()), pin.pincode)
    table: dict[tuple[str, str], PriceQuote] = {}
    for pid, entries in prices.items():
        for e in entries:
            table[(pid, e.platform_id)] = PriceQuote(
                price_paise=e.price_paise,
                observed_at=e.observed_at,
                confidence=e.confidence,
                in_stock=e.in_stock,
                listing_id=e.listing_id,
            )
    fresh_cutoff = ctx.at - timedelta(minutes=MAX_AGE_MINUTES)
    need = {
        (pid, pl)
        for pid in products
        for pl in platforms
        if (q := table.get((pid, pl))) is None or not q.in_stock or q.observed_at < fresh_cutoff
    }
    refresh_cutoff = ctx.at - timedelta(minutes=get_settings().refresh_min_age_minutes)
    stale_golden = any(
        p.is_golden
        and any(
            (q := table.get((pid, pl))) is None or q.observed_at < refresh_cutoff
            for pl in platforms
        )
        for pid, p in products.items()
    )
    refresh_enqueued = await _maybe_refresh(redis, queue, pin, stale_golden)
    sub_products: dict[str, Product] = {}
    subs = await _substitutes(session, products, need, pin.pincode, sub_products)

    cart = [CartLine(pid, qty, product_title(products[pid])) for pid, qty in req.items]
    res: CompareResult = compare(
        cart,
        platforms,
        rule_sets,
        ctx,
        lambda pid, pl: table.get((pid, pl)),
        lambda pid, pl: subs.get((pid, pl), []),
        include_split=req.include_split,
        max_age_minutes=MAX_AGE_MINUTES,
    )
    titles = {c.product_id: c.title for c in cart}
    return Computed(
        options=[_option_payload(o, titles, sub_products) for o in res.options],
        explanation=res.explanation,
        rule_versions=res.rule_versions,
        platforms=platforms,
        refresh_enqueued=refresh_enqueued,
    )


async def run_compare(
    session: AsyncSession,
    redis: Redis | None,
    queue: JobQueue | None,
    user_id: str,
    req: CompareRequest,
    memberships: frozenset[str],
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if not req.items:
        raise ApiError(422, "empty_cart", "add at least one item to compare")
    pin = await session.get(Pincode, req.pincode)
    if pin is None:
        raise ApiError(404, "unknown_pincode", f"pincode {req.pincode} is not supported yet")
    products = {
        str(p.id): p
        for p in (
            await session.execute(select(Product).where(Product.id.in_([i for i, _ in req.items])))
        ).scalars()
    }
    unknown = sorted({i for i, _ in req.items} - set(products))
    if unknown:
        raise ApiError(422, "unknown_product", f"unknown product ids: {', '.join(unknown)}")

    local_time = req.local_time or now.astimezone(IST).time().replace(second=0, microsecond=0)
    ctx = CompareContext(
        pincode=pin.pincode,
        city=pin.city,
        local_time=local_time,
        at=now,
        conditions=frozenset({"rain"}) if req.rain else frozenset(),
        conditions_unknown=req.rain is None,
        memberships=memberships,
    )

    epoch = (await redis.get(FEES_EPOCH_KEY)) if redis is not None else None
    key = _cache_key(req, local_time, memberships, str(epoch or "0"))
    computed: Computed | None = None
    cache_hit = False
    if redis is not None:
        cached = await redis.get(key)
        if cached:
            computed = Computed(**json.loads(cached))
            computed.refresh_enqueued = False
            cache_hit = True
    if computed is None:
        computed = await _compute(session, redis, queue, req, pin, products, ctx)
        if redis is not None:
            await redis.set(
                key, json.dumps(computed.__dict__), ex=get_settings().compare_cache_seconds
            )

    all_platforms = sorted({p for o in computed.options for p in o["platforms"]})
    badges = await platform_badges(session, all_platforms, pin.cluster_id, local_time)

    quote = Quote(
        cart_id=req.cart_id,
        user_id=user_id,
        pincode=pin.pincode,
        context={
            "items": [{"product_id": p, "qty": q} for p, q in req.items],
            "local_time": local_time.strftime("%H:%M"),
            "rain": req.rain,
            "include_split": req.include_split,
            "memberships": sorted(memberships),
            "platforms": computed.platforms,
            "cache_hit": cache_hit,
            "refresh_enqueued": computed.refresh_enqueued,
            "explanation": computed.explanation,
            "rule_versions": computed.rule_versions,
        },
        created_at=now,
    )
    session.add(quote)
    await session.flush()
    out_options = []
    for o in computed.options:
        badge = option_badge(badges, o["platforms"])
        row = QuoteOption(
            quote_id=quote.id,
            kind=QuoteOptionKind(o["kind"]),
            platforms=o["platforms"],
            subtotal_paise=o["subtotal_paise"],
            fees=o["fee_lines"],
            total_min=o["total_min"],
            total_expected=o["total_expected"],
            total_max=o["total_max"],
            confidence=o["confidence"],
            missing=o["missing"],
            rule_set_ids=o["rule_set_ids"],
            rank=o["rank"],
            excluded_reason=o["excluded_reason"],
            detail=o,
        )
        session.add(row)
        await session.flush()
        out_options.append(_public_option(str(row.id), o, badge.as_dict()))
    await session.commit()
    return {
        "quote_id": str(quote.id),
        "generated_at": now.isoformat(),
        "pincode": pin.pincode,
        "local_time": local_time.strftime("%H:%M"),
        "options": out_options,
        "explanation": computed.explanation,
        "rule_versions": computed.rule_versions,
        "disclaimer": DISCLAIMER,
        "affiliate_disclosure": AFFILIATE_DISCLOSURE,
        # Chosen after ranking and kept out of `options` and the compare cache.
        "sponsored": await sponsored.for_cart(session, products.values(), now),
    }


def _public_option(option_id: str, o: dict[str, Any], badge: dict[str, Any]) -> dict[str, Any]:
    public = {k: v for k, v in o.items() if k != "rule_set_ids"}
    return {"option_id": option_id, **public, "accuracy_badge": badge}


async def load_quote(session: AsyncSession, user_id: str, quote_id: str) -> dict[str, Any]:
    quote = await session.scalar(
        select(Quote).where(Quote.id == quote_id, Quote.user_id == user_id)
    )
    if quote is None:
        raise ApiError(404, "not_found", "quote not found")
    rows = list(
        (
            await session.execute(
                select(QuoteOption)
                .where(QuoteOption.quote_id == quote.id)
                .order_by(QuoteOption.rank.asc().nulls_last(), QuoteOption.id)
            )
        ).scalars()
    )
    pin = await session.get(Pincode, quote.pincode)
    ctx = quote.context
    h, m = (int(x) for x in ctx.get("local_time", "12:00").split(":"))
    platforms = sorted({p for r in rows for p in r.platforms})
    badges = await platform_badges(session, platforms, pin.cluster_id if pin else None, time(h, m))
    return {
        "quote_id": str(quote.id),
        "generated_at": quote.created_at.isoformat(),
        "pincode": quote.pincode,
        "local_time": ctx.get("local_time"),
        "options": [
            _public_option(str(r.id), r.detail, option_badge(badges, r.platforms).as_dict())
            for r in rows
        ],
        "explanation": ctx.get("explanation", []),
        "rule_versions": ctx.get("rule_versions", []),
        "disclaimer": DISCLAIMER,
        "affiliate_disclosure": AFFILIATE_DISCLOSURE,
        "sponsored": [],
    }


async def price_elsewhere(
    session: AsyncSession,
    redis: Redis | None,
    pin: Pincode,
    items: list[tuple[str, int]],
    ctx: CompareContext,
    exclude_platforms: frozenset[str],
) -> list[dict[str, Any]]:
    """Single-app options for a known cart on other platforms (no quote is stored).
    Used by the Fee X-ray to show what the same items would have cost elsewhere."""
    if not items:
        return []
    products = {
        str(p.id): p
        for p in (
            await session.execute(select(Product).where(Product.id.in_([i for i, _ in items])))
        ).scalars()
    }
    req = CompareRequest(
        items=[i for i in items if i[0] in products], pincode=pin.pincode, include_split=False
    )
    computed = await _compute(session, redis, None, req, pin, products, ctx, exclude_platforms)
    return computed.options
