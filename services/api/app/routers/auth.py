"""Sign-in: anonymous device session, Google ID token, token refresh."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_session
from app.errors import ApiError
from app.tokens import GoogleVerifier, decode_token, get_google_verifier, issue_tokens
from app.users import DEVICE_ID_PATTERN, get_or_create_anonymous_user, upgrade_to_google

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    auth_provider: str


class DeviceIn(BaseModel):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)


class GoogleIn(BaseModel):
    id_token: str = Field(min_length=20, max_length=4096)
    device_id: str | None = Field(default=None, pattern=DEVICE_ID_PATTERN)


class RefreshIn(BaseModel):
    refresh_token: str


def _out(user_id: str, provider: str) -> TokenOut:
    t = issue_tokens(user_id)
    return TokenOut(
        access_token=t.access_token,
        refresh_token=t.refresh_token,
        expires_in=t.expires_in,
        user_id=user_id,
        auth_provider=provider,
    )


@router.post("/device", response_model=TokenOut)
async def device_session(
    body: DeviceIn, session: Annotated[AsyncSession, Depends(get_session)]
) -> TokenOut:
    """Anonymous session for an app install; can be upgraded with /auth/google later."""
    user_id = await get_or_create_anonymous_user(session, body.device_id)
    await session.commit()
    return _out(user_id, "anonymous")


@router.post("/google", response_model=TokenOut)
async def google_sign_in(
    body: GoogleIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    verifier: Annotated[GoogleVerifier, Depends(get_google_verifier)],
) -> TokenOut:
    identity = verifier.verify(body.id_token)
    user_id = await upgrade_to_google(session, body.device_id, identity.sub)
    await session.commit()
    return _out(user_id, "google")


@router.post("/refresh", response_model=TokenOut)
async def refresh(
    body: RefreshIn, session: Annotated[AsyncSession, Depends(get_session)]
) -> TokenOut:
    user_id = decode_token(body.refresh_token, "refresh")
    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None or user.deleted_at is not None:
        raise ApiError(401, "unauthorized", "unknown or deleted user")
    return _out(user_id, user.auth_provider)
