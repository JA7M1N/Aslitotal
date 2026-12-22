"""Seed synthetic matched verifications (dev only), then recompute stats.

    python -m app.accuracy.seed [--pincode 560034] [--platform zepto] [--n 30]

Rows are clearly synthetic (users with auth_provider="synthetic") and land in the
current IST time band, so the compare badge for that platform can be checked right away.
"""

from __future__ import annotations

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta

from app.accuracy.stats import compute_accuracy_stats
from app.config import get_settings
from app.db.models import User, Verification
from app.db.session import get_sessionmaker
from asli_core.domain import PlatformId, VerificationStatus


async def seed(pincode: str, platform: PlatformId, n: int, seed_value: int = 14) -> None:
    if get_settings().environment == "production":
        raise SystemExit("refusing to seed synthetic verifications in production")
    rng = random.Random(seed_value)
    now = datetime.now(UTC)
    async with get_sessionmaker()() as session, session.begin():
        user = User(auth_provider="synthetic", auth_sub=f"seed-accuracy-{now.isoformat()}")
        session.add(user)
        await session.flush()
        for i in range(n):
            err = rng.choice([0, 100, -100, 200, -300, 500]) if i % 10 else 2500
            session.add(
                Verification(
                    user_id=user.id,
                    platform_id=platform,
                    pincode=pincode,
                    status=VerificationStatus.MATCHED,
                    captured_at=now - timedelta(minutes=5 + i),
                    actual_total_paise=30000 + err,
                    error_paise=err,
                    quote_link="linked",
                )
            )
        await session.flush()
        report = await compute_accuracy_stats(session)
    print(f"seeded {n} verifications for {platform.value} at {pincode}: {report}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pincode", default="560034")
    ap.add_argument("--platform", default="zepto", choices=[p.value for p in PlatformId])
    ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    asyncio.run(seed(a.pincode, PlatformId(a.platform), a.n))


if __name__ == "__main__":
    main()
