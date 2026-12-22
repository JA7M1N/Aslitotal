"""Log and error-report scrubbing: no phone numbers, emails or precise coordinates leave the app.

Used by the logging filter (all API and worker loggers) and by Sentry's before_send hook.
"""

from __future__ import annotations

import logging
import re
from typing import Any

# key=value coordinates are rounded to 3 dp (about 100 m), which the app stores anyway.
_COORD_KV = re.compile(
    r"(?P<key>\b(?:lat|lng|lon|latitude|longitude)\"?\s*[=:]\s*\"?)(?P<val>-?\d{1,3}\.\d+)",
    re.IGNORECASE,
)
# Bare "12.971599, 77.594566" pairs (4+ decimals) inside India's bounding box are redacted.
_COORD_PAIR = re.compile(r"(?<![\d.])(?P<a>[0-3]?\d\.\d{4,})\s*,\s*(?P<b>[6-9]\d\.\d{4,})(?![\d.])")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Indian mobile numbers: optional +91 / 91 / 0, then 10 digits starting 6-9 (spaces/dashes allowed).
_PHONE = re.compile(r"(?<![\w+])(?:\+?91[\s-]?|0)?[6-9](?:[\s-]?\d){9}(?!\d)")

REDACTED_EMAIL = "[email]"
REDACTED_PHONE = "[phone]"
REDACTED_COORDS = "[coords]"


def scrub_coordinates(text: str) -> str:
    text = _COORD_KV.sub(lambda m: f"{m['key']}{round(float(m['val']), 3)}", text)
    return _COORD_PAIR.sub(REDACTED_COORDS, text)


def scrub_text(text: str) -> str:
    text = _EMAIL.sub(REDACTED_EMAIL, text)
    text = scrub_coordinates(text)
    return _PHONE.sub(REDACTED_PHONE, text)


def scrub_value(v: Any, depth: int = 0) -> Any:
    """Recursively scrub strings in dicts/lists/tuples (Sentry events, log args)."""
    if depth > 12:
        return v
    if isinstance(v, str):
        return scrub_text(v)
    if isinstance(v, dict):
        return {k: scrub_value(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [scrub_value(x, depth + 1) for x in v]
    if isinstance(v, tuple):
        return tuple(scrub_value(x, depth + 1) for x in v)
    return v


SENSITIVE_KEYS = {"authorization", "cookie", "x-api-key", "x-device-id", "password", "token"}


def sentry_before_send(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sentry before_send: drop auth headers/cookies and scrub PII from every string."""
    req = event.get("request")
    if isinstance(req, dict):
        headers = req.get("headers")
        if isinstance(headers, dict):
            req["headers"] = {
                k: ("[filtered]" if k.lower() in SENSITIVE_KEYS else v) for k, v in headers.items()
            }
        req.pop("cookies", None)
        req.pop("data", None)  # request bodies may hold OCR text or cart contents
    user = event.get("user")
    if isinstance(user, dict):
        event["user"] = {k: v for k, v in user.items() if k == "id"}
    return scrub_value(event)  # type: ignore[no-any-return]


class ScrubFilter(logging.Filter):
    """Rewrites a record's message and args with PII removed."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = scrub_text(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(scrub_value(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = scrub_value(record.args)
        return True


# Old name kept for imports from earlier prompts.
CoordinateScrubFilter = ScrubFilter


def install_log_scrubbing() -> None:
    flt = ScrubFilter()
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error", "app", "worker", "arq"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, ScrubFilter) for f in logger.filters):
            logger.addFilter(flt)
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, ScrubFilter) for f in handler.filters):
            handler.addFilter(flt)


def init_sentry(dsn: str, environment: str, release: str | None = None) -> bool:
    """Start Sentry with PII scrubbing. No-op without a DSN or without sentry-sdk installed."""
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - optional dependency
        logging.getLogger(__name__).warning("SENTRY_DSN set but sentry-sdk is not installed")
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        send_default_pii=False,
        before_send=sentry_before_send,  # type: ignore[arg-type]
        traces_sample_rate=0.0,
    )
    return True
