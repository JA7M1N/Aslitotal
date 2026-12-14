"""Interim user identity: an anonymous user per app install (X-Device-Id header).

The app generates a random install id and sends it on every request. Prompt 11 adds sign-in
(Google) and links the anonymous user to it. Never send platform credentials here.
"""

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Consent, User
from app.db.session import get_session
from app.errors import ApiError
from asli_core.domain import ConsentPurpose

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{16,128}$"


async def get_or_create_anonymous_user(session: AsyncSession, device_id: str) -> str:
    await session.execute(
        insert(User)
        .values(auth_provider="anonymous", auth_sub=device_id)
        .on_conflict_do_nothing(index_elements=["auth_provider", "auth_sub"])
    )
    user_id = await session.scalar(
        select(User.id).where(
            User.auth_provider == "anonymous",
            User.auth_sub == device_id,
            User.deleted_at.is_(None),
        )
    )
    if user_id is None:
        raise ApiError(403, "user_deleted", "this account was deleted")
    return str(user_id)


async def current_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    x_device_id: Annotated[str | None, Header(pattern=DEVICE_ID_PATTERN)] = None,
) -> str:
    if not x_device_id:
        raise ApiError(401, "unauthorized", "X-Device-Id header required")
    user_id = await get_or_create_anonymous_user(session, x_device_id)
    await session.commit()
    return user_id


CurrentUser = Annotated[str, Depends(current_user)]


async def has_consent(session: AsyncSession, user_id: str, purpose: ConsentPurpose) -> bool:
    """Latest consent record for the purpose wins."""
    granted = await session.scalar(
        select(Consent.granted)
        .where(Consent.user_id == user_id, Consent.purpose == purpose)
        .order_by(Consent.ts.desc(), Consent.id.desc())
        .limit(1)
    )
    return bool(granted)
