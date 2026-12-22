"""Admin login and admin JWTs (scope "admin", role claim)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import totp
from app.admin.passwords import verify_password
from app.config import get_settings
from app.db.models import AdminUser, AuditLog
from app.errors import ApiError
from app.tokens import ALGORITHM, ISSUER

Role = Literal["admin", "editor"]
ADMIN_TOKEN_TTL = timedelta(hours=8)


@dataclass(frozen=True)
class AdminPrincipal:
    id: str
    email: str
    role: Role

    @property
    def actor(self) -> str:
        return f"admin:{self.email}"


def issue_admin_token(admin: AdminPrincipal, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    claims = {
        "sub": admin.id,
        "email": admin.email,
        "role": admin.role,
        "scope": "admin",
        "typ": "admin",
        "iss": ISSUER,
        "iat": int(now.timestamp()),
        "exp": int((now + ADMIN_TOKEN_TTL).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)


def decode_admin_token(token: str) -> AdminPrincipal:
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "sub", "typ", "scope", "role"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise ApiError(401, "token_expired", "admin session expired") from e
    except jwt.PyJWTError as e:
        raise ApiError(401, "unauthorized", "admin token required") from e
    if claims.get("typ") != "admin" or claims.get("scope") != "admin":
        raise ApiError(401, "unauthorized", "admin token required")
    if claims["role"] not in ("admin", "editor"):
        raise ApiError(403, "forbidden", "unknown admin role")
    return AdminPrincipal(str(claims["sub"]), str(claims.get("email", "")), claims["role"])


async def login(
    session: AsyncSession, email: str, password: str, code: str, now: datetime | None = None
) -> tuple[str, AdminPrincipal]:
    """Email + password + TOTP. The same error for every failure, so nothing leaks."""
    now = now or datetime.now(UTC)
    user = await session.scalar(
        select(AdminUser).where(func.lower(AdminUser.email) == email.strip().lower())
    )
    ok = (
        user is not None
        and user.active
        and verify_password(password, user.password_hash)
        and totp.verify(user.totp_secret, code, at=now.timestamp())
    )
    if not ok or user is None:
        raise ApiError(401, "invalid_credentials", "email, password or code is wrong")
    user.last_login_at = now
    principal = AdminPrincipal(str(user.id), user.email, user.role)  # type: ignore[arg-type]
    session.add(
        AuditLog(
            actor=principal.actor, action="admin.login", entity="admin_user", entity_id=user.id
        )
    )
    await session.flush()
    return issue_admin_token(principal, now), principal
