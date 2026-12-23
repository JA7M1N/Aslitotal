"""User data export (DPDP right to access): JSON of everything tied to a user id.

Never included: screenshots (deleted within 7 days anyway), raw OCR text, push-token values,
embeddings, other people's data.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.storage import ObjectStore

EXPORT_PREFIX = "user-exports/"
FORMAT_VERSION = 1

# (section, model, user column, columns left out)
SECTIONS: list[tuple[str, type[Any], str, set[str]]] = [
    ("consents", m.Consent, "user_id", {"user_id"}),
    ("memberships", m.UserMembership, "user_id", {"user_id"}),
    ("addresses", m.Address, "user_id", {"user_id"}),
    ("households_owned", m.Household, "owner_user_id", {"owner_user_id"}),
    ("household_memberships", m.HouseholdMember, "user_id", {"user_id"}),
    ("carts", m.Cart, "user_id", {"user_id"}),
    ("quotes", m.Quote, "user_id", {"user_id"}),
    ("verifications", m.Verification, "user_id", {"user_id", "image_key", "raw_blocks"}),
    ("price_contributions", m.PriceObservation, "contributor_user_id", {"contributor_user_id"}),
    ("savings_ledger", m.SavingsLedger, "user_id", {"user_id"}),
    ("savings_entries", m.SavingsEntry, "user_id", {"user_id"}),
    ("price_alerts", m.Alert, "user_id", {"user_id"}),
    ("push_devices", m.PushToken, "user_id", {"user_id", "token"}),
    ("notifications", m.NotificationLog, "user_id", {"user_id"}),
    ("affiliate_clicks", m.AffiliateClick, "user_id", {"user_id"}),
    ("waitlist", m.WaitlistEntry, "user_id", {"user_id"}),
]


def _jsonable(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, Enum):
        return v.value
    return v


def row_dict(obj: Any, exclude: set[str]) -> dict[str, Any]:
    return {
        a.key: _jsonable(getattr(obj, a.key))
        for a in inspect(obj).mapper.column_attrs
        if a.key not in exclude and a.key != "embedding"
    }


async def collect(session: AsyncSession, user_id: str) -> dict[str, Any]:
    user = await session.get(m.User, user_id)
    if user is None:
        raise LookupError(user_id)
    out: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "user": row_dict(user, {"auth_sub"}),
        "note": (
            "Screenshots are deleted within 7 days of upload and are not included. "
            "Prices you contributed stay in AsliTotal without your id if you delete your account."
        ),
    }
    for name, model, col, exclude in SECTIONS:
        rows = (await session.scalars(select(model).where(getattr(model, col) == user_id))).all()
        out[name] = [row_dict(r, exclude) for r in rows]
    cart_ids = [c["id"] for c in out["carts"]]
    if cart_ids:
        items = await session.scalars(select(m.CartItem).where(m.CartItem.cart_id.in_(cart_ids)))
        out["cart_items"] = [row_dict(i, set()) for i in items]
    quote_ids = [q["id"] for q in out["quotes"]]
    if quote_ids:
        opts = await session.scalars(
            select(m.QuoteOption).where(m.QuoteOption.quote_id.in_(quote_ids))
        )
        out["quote_options"] = [row_dict(o, set()) for o in opts]
    ver_ids = [v["id"] for v in out["verifications"]]
    if ver_ids:
        fees = await session.scalars(
            select(m.FeeObservation).where(or_(m.FeeObservation.verification_id.in_(ver_ids)))
        )
        out["fees_from_your_checkouts"] = [row_dict(f, set()) for f in fees]
    return out


async def build_user_export(
    session: AsyncSession, export_id: str, store: ObjectStore
) -> m.DataExport:
    exp = await session.get(m.DataExport, export_id)
    if exp is None:
        raise LookupError(export_id)
    if exp.status == "done":
        return exp
    try:
        data = await collect(session, exp.user_id)
        key = f"{EXPORT_PREFIX}{exp.user_id}/{exp.id}.json"
        store.put_bytes(
            key, json.dumps(data, indent=2, sort_keys=True).encode(), "application/json"
        )
        exp.object_key = key
        exp.status = "done"
    except Exception as e:  # noqa: BLE001 - surfaced to the user as a failed export
        exp.status = "failed"
        exp.error = type(e).__name__
    exp.finished_at = datetime.now(UTC)
    await session.flush()
    return exp
