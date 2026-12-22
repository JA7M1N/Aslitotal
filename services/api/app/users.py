"""User identity.

Requests carry `Authorization: Bearer <access token>` (from /v1/auth/device or /v1/auth/google).
The older `X-Device-Id` header still works and maps to the same anonymous user, so app builds
from before sign-in keep working. A device user can later be upgraded to a Google account.
Never send platform credentials here.
"""

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Cart, Consent, Quote, User, UserMembership, Verification
from app.db.session import get_session
from app.errors import ApiError
from app.tokens import decode_token
from asli_core.domain import ConsentPurpose

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{16,128}$"


async def get_or_create_user(session: AsyncSession, provider: str, sub: str) -> str:
    await session.execute(
        insert(User)
        .values(auth_provider=provider, auth_sub=sub)
        .on_conflict_do_nothing(index_elements=["auth_provider", "auth_sub"])
    )
    user_id = await session.scalar(
        select(User.id).where(
            User.auth_provider == provider, User.auth_sub == sub, User.deleted_at.is_(None)
        )
    )
    if user_id is None:
        raise ApiError(403, "user_deleted", "this account was deleted")
    return str(user_id)


async def get_or_create_anonymous_user(session: AsyncSession, device_id: str) -> str:
    return await get_or_create_user(session, "anonymous", device_id)


async def upgrade_to_google(session: AsyncSession, device_id: str | None, google_sub: str) -> str:
    """Sign in with Google. If this device had an anonymous user, keep its data:
    - no Google user yet: the anonymous user becomes the Google user (same id);
    - Google user exists: carts, quotes, verifications and memberships move to it."""
    existing = await session.scalar(
        select(User).where(User.auth_provider == "google", User.auth_sub == google_sub)
    )
    if existing is not None and existing.deleted_at is not None:
        raise ApiError(403, "user_deleted", "this account was deleted")
    anon = None
    if device_id:
        anon = await session.scalar(
            select(User).where(
                User.auth_provider == "anonymous",
                User.auth_sub == device_id,
                User.deleted_at.is_(None),
            )
        )
    if existing is None:
        if anon is not None:
            anon.auth_provider = "google"
            anon.auth_sub = google_sub
            await session.flush()
            return str(anon.id)
        return await get_or_create_user(session, "google", google_sub)
    if anon is not None and anon.id != existing.id:
        for model in (Cart, Quote, Verification):
            await session.execute(
                update(model).where(model.user_id == anon.id).values(user_id=existing.id)
            )
        own = {
            (m.platform_id, m.membership)
            for m in (
                await session.execute(
                    select(UserMembership).where(UserMembership.user_id == existing.id)
                )
            ).scalars()
        }
        for m in (
            await session.execute(select(UserMembership).where(UserMembership.user_id == anon.id))
        ).scalars():
            if (m.platform_id, m.membership) not in own:
                session.add(
                    UserMembership(
                        user_id=existing.id,
                        platform_id=m.platform_id,
                        membership=m.membership,
                        active=m.active,
                    )
                )
        await session.flush()
    return str(existing.id)


async def current_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
    x_device_id: Annotated[str | None, Header(pattern=DEVICE_ID_PATTERN)] = None,
) -> str:
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise ApiError(401, "unauthorized", "expected a Bearer token")
        user_id = decode_token(token, "access")
        row = (
            await session.execute(select(User.id, User.deleted_at).where(User.id == user_id))
        ).first()
        if row is None or row.deleted_at is not None:
            raise ApiError(401, "unauthorized", "unknown or deleted user")
        return user_id
    if not x_device_id:
        raise ApiError(401, "unauthorized", "sign in or send X-Device-Id")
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
