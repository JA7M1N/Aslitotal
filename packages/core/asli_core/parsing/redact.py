"""PII redaction for OCR text. Mirrors apps/mobile/src/features/ocr/redact.ts.

The app redacts on-device before upload; the API runs this again as defence in depth.
Both implementations are tested against the same fixture file
(apps/mobile/src/features/ocr/__fixtures__/ocr_samples.json).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

PHONE_RE = re.compile(r"(?<![\dA-Za-z])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Order / transaction ids: 10+ alphanumerics (dashes allowed) containing at least one digit.
LONG_ID_RE = re.compile(r"(?<![A-Za-z0-9-])(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{10,}(?![A-Za-z0-9-])")
PINCODE_RE = re.compile(r"(?<![\d₹.,])(?<!rs)(?<!rs\.)(?<!rs\. )[1-9]\d{5}(?![\d.,])", re.I)
ADDRESS_KEY_RE = re.compile(
    r"^\s*(deliver(?:ing)?\s+to|delivery\s+address|address|flat|house|name)\b\s*[:\-]?",
    re.I,
)
MONEY_RE = re.compile(r"(?:₹|\brs\.?)\s*\d", re.I)
ADDRESS_FOLLOW_LINES = 2

MASK_PHONE = "[phone]"
MASK_EMAIL = "[email]"
MASK_ID = "[id]"
MASK_ADDRESS = "[address]"


def redact_line(line: str, pincode: str) -> str:
    line = EMAIL_RE.sub(MASK_EMAIL, line)
    line = PHONE_RE.sub(MASK_PHONE, line)
    line = PINCODE_RE.sub(pincode, line)
    return LONG_ID_RE.sub(lambda m: m.group(0) if m.group(0) == pincode else MASK_ID, line)


def redact_lines(lines: Sequence[str], pincode: str) -> list[str]:
    """Redact a list of OCR lines (in reading order). `pincode` is the user's selected one."""
    out: list[str] = []
    follow = 0
    for raw in lines:
        if m := ADDRESS_KEY_RE.match(raw):
            out.append(f"{m.group(0).rstrip()} {MASK_ADDRESS}")
            follow = ADDRESS_FOLLOW_LINES
            continue
        if follow and not MONEY_RE.search(raw):
            follow -= 1
            out.append(MASK_ADDRESS)
            continue
        follow = 0
        out.append(redact_line(raw, pincode))
    return out


def redact_text(text: str, pincode: str) -> str:
    return "\n".join(redact_lines(text.splitlines(), pincode))


def contains_pii(text: str) -> bool:
    """True if text still looks like it holds a phone number or email (used by tests/API)."""
    return bool(EMAIL_RE.search(text) or PHONE_RE.search(text))
