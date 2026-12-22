"""Seed demo B2B data with mixed consents, build today's cells, and mint a demo org key.

    python -m app.b2b.seed_demo [--pincode 560034]

Refuses to run in production. Prints the demo API key once.
"""

from __future__ import annotations

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.b2b.aggregate import IST, build_b2b_daily
from app.b2b.keys import hash_key, key_prefix, new_key
from app.config import get_settings
from app.db.models import B2BApiKey, B2BOrg, Consent, PlatformListing, PriceObservation, User
from app.db.session import get_sessionmaker

# (label, consent state); only "granted" rows may reach B2B data.
USERS = [(f"granted-{i}", True) for i in range(6)] + [
    ("no-consent-0", None),
    ("no-consent-1", None),
    ("revoked-0", False),
]


async def run(pincode: str, days: int) -> None:
    if get_settings().environment == "production":
        raise SystemExit("refusing to seed demo data in production")
    rng = random.Random(18)
    async with get_sessionmaker()() as session, session.begin():
        users: list[tuple[str, bool | None]] = []
        for label, state in USERS:
            u = User(auth_provider="anonymous", auth_sub=f"b2b-demo-{label}")
            session.add(u)
            await session.flush()
            if state is not None:
                session.add(
                    Consent(user_id=u.id, purpose="b2b_aggregate", version="v1", granted=True)
                )
                if state is False:
                    await session.flush()
                    session.add(
                        Consent(
                            user_id=u.id,
                            purpose="b2b_aggregate",
                            version="v1",
                            granted=False,
                            ts=datetime.now(UTC) + timedelta(seconds=1),
                        )
                    )
            users.append((str(u.id), state))
        listings = list(
            await session.scalars(
                select(PlatformListing)
                .where(
                    PlatformListing.product_id.is_not(None),
                    PlatformListing.match_status.in_(["auto", "confirmed"]),
                )
                .order_by(PlatformListing.platform_id, PlatformListing.id)
                .limit(40)
            )
        )
        today = datetime.now(UTC).astimezone(IST).date()
        n = 0
        for d in range(days):
            day = today - timedelta(days=d)
            at = datetime.combine(day, datetime.min.time(), IST).replace(hour=11)
            for lst in listings:
                base = rng.randint(3000, 30000)
                for uid, _ in users:
                    price = base + rng.randint(-300, 300)
                    session.add(
                        PriceObservation(
                            listing_id=lst.id,
                            pincode=pincode,
                            price_paise=price,
                            mrp_paise=base + 2000,
                            in_stock=rng.random() > 0.15,
                            observed_at=at + timedelta(minutes=rng.randint(0, 300)),
                            source="contributed",
                            confidence=0.9,
                            contributor_user_id=uid,
                        )
                    )
                    n += 1
        await session.flush()
        cells = suppressed = 0
        for d in range(days):
            rep = await build_b2b_daily(session, today - timedelta(days=d))
            cells += rep.cells
            suppressed += rep.suppressed
        org = B2BOrg(name="Demo Brand Pvt Ltd", plan="growth")
        session.add(org)
        await session.flush()
        plain = new_key()
        session.add(
            B2BApiKey(
                org_id=org.id,
                key_hash=hash_key(plain),
                key_prefix=key_prefix(plain),
                scopes=["prices", "availability", "fee_index", "watchlists", "exports"],
                rate_limit_per_min=120,
            )
        )
    print(f"observations={n} cells={cells} suppressed={suppressed}")
    print(f"demo org key (shown once): {plain}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pincode", default="560034")
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    asyncio.run(run(a.pincode, a.days))


if __name__ == "__main__":
    main()
