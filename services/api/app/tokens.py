"""Our JWTs (short-lived access + refresh) and Google ID-token verification.

We never see or store platform credentials. Google sign-in only proves who the user is.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal, Protocol

import jwt

from app.config import get_settings
from app.errors import ApiError

ALGORITHM = "HS256"
ISSUER = "aslitotal"
GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

TokenType = Literal["access", "refresh"]


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int  # seconds until the access token expires
    token_type: str = "bearer"


def _encode(user_id: str, typ: TokenType, ttl: timedelta, now: datetime) -> str:
    claims = {
        "sub": user_id,
        "typ": typ,
        "iss": ISSUER,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)


def issue_tokens(user_id: str, now: datetime | None = None) -> TokenPair:
    s = get_settings()
    now = now or datetime.now(UTC)
    access_ttl = timedelta(minutes=s.jwt_access_ttl_minutes)
    return TokenPair(
        access_token=_encode(user_id, "access", access_ttl, now),
        refresh_token=_encode(user_id, "refresh", timedelta(days=s.jwt_refresh_ttl_days), now),
        expires_in=int(access_ttl.total_seconds()),
    )


def decode_token(token: str, typ: TokenType) -> str:
    """Return the user id, or raise 401."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "sub", "typ"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise ApiError(401, "token_expired", "token expired") from e
    except jwt.PyJWTError as e:
        raise ApiError(401, "invalid_token", "invalid token") from e
    if claims.get("typ") != typ:
        raise ApiError(401, "invalid_token", f"expected a {typ} token")
    return str(claims["sub"])


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email_verified: bool


class GoogleVerifier(Protocol):
    def verify(self, id_token: str) -> GoogleIdentity: ...


class JwksGoogleVerifier:
    """Verifies a Google ID token's signature (Google JWKS), issuer, audience and expiry."""

    def __init__(self) -> None:
        self._jwks = jwt.PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, lifespan=3600)

    def verify(self, id_token: str) -> GoogleIdentity:
        audiences = get_settings().google_client_ids
        if not audiences:
            raise ApiError(503, "google_sign_in_disabled", "Google sign-in is not configured")
        try:
            key = self._jwks.get_signing_key_from_jwt(id_token)
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256"],
                audience=audiences,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as e:
            raise ApiError(401, "invalid_google_token", "Google sign-in failed") from e
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise ApiError(401, "invalid_google_token", "Google sign-in failed")
        return GoogleIdentity(
            sub=str(claims["sub"]), email_verified=bool(claims.get("email_verified"))
        )


@lru_cache
def get_google_verifier() -> GoogleVerifier:
    return JwksGoogleVerifier()
