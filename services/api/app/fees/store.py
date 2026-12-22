"""Fee rule sets in Postgres: load configs, publish versions, cached active-set lookup."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, FeeRuleSet
from app.db.repo.fees import active_fee_rule_set
from asli_core.domain import FeeRuleStatus, PlatformId
from asli_core.fees import FeeConfig, RuleSet, validate_config
from asli_core.fees.loader import iter_config_files

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
CACHE_PREFIX = "fees:active"
FEES_EPOCH_KEY = "fees:epoch"  # part of the compare cache key: bumping it drops cached quotes
CACHE_TTL_SECONDS = 3600


class PublishError(ValueError):
    pass


def to_rule_set(row: FeeRuleSet) -> RuleSet:
    return RuleSet(
        id=str(row.id),
        status=row.status.value,  # type: ignore[arg-type]
        effective_to=row.effective_to,
        config=FeeConfig.model_validate(row.config),
    )


async def create_draft(
    session: AsyncSession, doc: dict[str, Any], author: str, source_note: str | None = None
) -> FeeRuleSet:
    cfg = validate_config(doc)  # raises InvalidConfig
    exists = await session.scalar(
        select(FeeRuleSet.id).where(
            FeeRuleSet.platform_id == PlatformId(cfg.platform), FeeRuleSet.version == cfg.version
        )
    )
    if exists:
        raise PublishError(f"{cfg.platform} {cfg.version} already exists; versions are immutable")
    row = FeeRuleSet(
        platform_id=PlatformId(cfg.platform),
        version=cfg.version,
        scope_city=cfg.scope.city,
        scope_pincodes=list(cfg.scope.pincodes),
        config=doc,
        status=FeeRuleStatus.DRAFT,
        effective_from=cfg.effective_from,
        author=author,
        source_note=source_note or cfg.source,
    )
    session.add(row)
    await session.flush()
    return row


async def invalidate_cache(redis: Redis | None, platform: PlatformId | str) -> None:
    """Drop cached active sets for the platform, and every cached compare result."""
    if redis is None:
        return
    value = platform.value if isinstance(platform, PlatformId) else platform
    keys = [k async for k in redis.scan_iter(f"{CACHE_PREFIX}:{value}:*")]
    if keys:
        await redis.delete(*keys)
    await redis.incr(FEES_EPOCH_KEY)


async def publish(
    session: AsyncSession, rule_set_id: str, actor: str, redis: Redis | None = None
) -> FeeRuleSet:
    """Activate a draft; retire the active set with the same platform+scope; audit; bust cache."""
    row = await session.get(FeeRuleSet, rule_set_id, with_for_update=True)
    if row is None:
        raise PublishError("rule set not found")
    if row.status != FeeRuleStatus.DRAFT:
        raise PublishError(f"only drafts can be published (this one is {row.status.value})")
    now = datetime.now(UTC)
    previous = (
        await session.scalars(
            select(FeeRuleSet)
            .where(
                FeeRuleSet.platform_id == row.platform_id,
                FeeRuleSet.scope_city == row.scope_city,
                FeeRuleSet.scope_pincodes == row.scope_pincodes,
                FeeRuleSet.status == FeeRuleStatus.ACTIVE,
            )
            .with_for_update()
        )
    ).all()
    for prev in previous:
        prev.status = FeeRuleStatus.RETIRED
        # Close its window now (if it had already started; a never-started set keeps None).
        prev.effective_to = now if prev.effective_from < now else None
    await session.flush()
    row.status = FeeRuleStatus.ACTIVE
    session.add(
        AuditLog(
            actor=actor,
            action="fee_rules.publish",
            entity="fee_rule_set",
            entity_id=str(row.id),
            diff={
                "platform": row.platform_id.value,
                "version": row.version,
                "scope": {"city": row.scope_city, "pincodes": row.scope_pincodes},
                "retired": [p.version for p in previous],
            },
        )
    )
    await session.flush()
    await invalidate_cache(redis, row.platform_id)
    return row


def next_version(existing: set[str], now: datetime) -> str:
    """Today's date in IST plus the first free sequence number, e.g. "2026-12-23.2"."""
    day = now.astimezone(IST).strftime("%Y-%m-%d")
    n = 1
    while f"{day}.{n}" in existing:
        n += 1
    return f"{day}.{n}"


async def rollback(
    session: AsyncSession, rule_set_id: str, actor: str, redis: Redis | None = None
) -> FeeRuleSet:
    """Undo the last publish for this platform+scope.

    Versions are immutable and a retired set can't come back, so the config it replaced is
    re-published as a new version (copied verbatim apart from version/effective_from/source).
    """
    row = await session.get(FeeRuleSet, rule_set_id)
    if row is None:
        raise PublishError("rule set not found")
    if row.status != FeeRuleStatus.ACTIVE:
        raise PublishError("only the active rule set can be rolled back")
    previous = await session.scalar(
        select(FeeRuleSet)
        .where(
            FeeRuleSet.platform_id == row.platform_id,
            FeeRuleSet.scope_city == row.scope_city,
            FeeRuleSet.scope_pincodes == row.scope_pincodes,
            FeeRuleSet.status == FeeRuleStatus.RETIRED,
            FeeRuleSet.id != row.id,
        )
        .order_by(FeeRuleSet.effective_to.desc().nulls_last(), FeeRuleSet.created_at.desc())
        .limit(1)
    )
    if previous is None:
        raise PublishError("there is no earlier version to roll back to")
    now = datetime.now(UTC)
    versions = set(
        await session.scalars(
            select(FeeRuleSet.version).where(FeeRuleSet.platform_id == row.platform_id)
        )
    )
    doc = dict(previous.config)
    doc["version"] = next_version(versions, now)
    doc["effective_from"] = now.astimezone(IST).isoformat(timespec="seconds")
    doc["source"] = f"Rollback of {row.version} to {previous.version}"
    draft = await create_draft(session, doc, author=actor, source_note=doc["source"])
    restored = await publish(session, str(draft.id), actor, redis=redis)
    session.add(
        AuditLog(
            actor=actor,
            action="fee_rules.rollback",
            entity="fee_rule_set",
            entity_id=str(restored.id),
            diff={
                "platform": row.platform_id.value,
                "from_version": row.version,
                "to_version": previous.version,
                "new_version": restored.version,
            },
        )
    )
    await session.flush()
    return restored


async def active_for_scope(session: AsyncSession, row: FeeRuleSet) -> FeeRuleSet | None:
    """The active set with the same platform and scope as `row` (to compare a draft with)."""
    return await session.scalar(
        select(FeeRuleSet).where(
            FeeRuleSet.platform_id == row.platform_id,
            FeeRuleSet.scope_city == row.scope_city,
            FeeRuleSet.scope_pincodes == row.scope_pincodes,
            FeeRuleSet.status == FeeRuleStatus.ACTIVE,
        )
    )


@dataclass
class SyncReport:
    published: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


async def sync_configs_from_disk(
    session: AsyncSession, redis: Redis | None = None, root: Path | None = None
) -> SyncReport:
    """Load config files not yet in the DB and publish them (idempotent; startup + seed)."""
    report = SyncReport()
    for path in iter_config_files(root):
        name = f"{path.parent.name}/{path.stem}"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            cfg = validate_config(doc)
            existing = await session.scalar(
                select(FeeRuleSet).where(
                    FeeRuleSet.platform_id == PlatformId(cfg.platform),
                    FeeRuleSet.version == cfg.version,
                )
            )
            if existing is not None:
                report.skipped.append(name)
                continue
            draft = await create_draft(session, doc, author="config-sync")
            await publish(session, str(draft.id), actor="config-sync", redis=redis)
            report.published.append(name)
        except Exception as e:  # one bad file must not block the others
            log.warning("fee config %s not loaded: %s", name, e)
            report.errors.append(f"{name}: {e}")
    return report


async def get_active_rule_set(
    session: AsyncSession,
    platform: PlatformId,
    pincode: str,
    city: str,
    at: datetime | None = None,
    redis: Redis | None = None,
) -> RuleSet | None:
    """Active set for platform+pincode, cached in Redis (invalidated on publish)."""
    at = at or datetime.now(UTC)
    key = f"{CACHE_PREFIX}:{platform.value}:{city}:{pincode}"
    if redis is not None:
        cached = await redis.get(key)
        if cached:
            rs = RuleSet.model_validate_json(cached)
            if rs.config.effective_from <= at and (rs.effective_to is None or rs.effective_to > at):
                return rs
    row = await active_fee_rule_set(session, platform, pincode, city, at)
    if row is None:
        return None
    rs = to_rule_set(row)
    if redis is not None:
        await redis.set(key, rs.model_dump_json(), ex=CACHE_TTL_SECONDS)
    return rs
