"""RFC 6238 TOTP (SHA-1, 6 digits, 30 s), as used by authenticator apps."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    padded = secret.upper() + "=" * (-len(secret) % 8)
    return base64.b32decode(padded)


def code_at(secret: str, at: float) -> str:
    counter = int(at // STEP)
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def verify(secret: str, code: str, at: float | None = None, window: int = 1) -> bool:
    """Accepts the current step and +/- `window` steps of clock drift."""
    if not code.isdigit() or len(code) != DIGITS:
        return False
    now = time.time() if at is None else at
    return any(
        hmac.compare_digest(code_at(secret, now + i * STEP), code)
        for i in range(-window, window + 1)
    )


def provisioning_uri(secret: str, email: str, issuer: str = "AsliTotal Admin") -> str:
    return (
        f"otpauth://totp/{quote(issuer)}:{quote(email)}"
        f"?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}"
    )
