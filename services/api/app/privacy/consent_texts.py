"""Versioned consent texts from docs/consent/*.md (front matter: purpose, version, title)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from asli_core.domain import ConsentPurpose

_DEFAULT_DIR = Path(__file__).resolve().parents[4] / "docs" / "consent"


@dataclass(frozen=True)
class ConsentText:
    purpose: ConsentPurpose
    version: str
    title: str
    body_md: str


def texts_dir() -> Path:
    return Path(os.environ.get("CONSENT_TEXTS_DIR", str(_DEFAULT_DIR)))


def parse(text: str) -> ConsentText:
    if not text.startswith("---\n"):
        raise ValueError("consent text needs front matter")
    head, _, body = text[4:].partition("\n---\n")
    meta = dict(
        (k.strip(), v.strip()) for k, _, v in (line.partition(":") for line in head.splitlines())
    )
    return ConsentText(
        purpose=ConsentPurpose(meta["purpose"]),
        version=meta["version"],
        title=meta["title"],
        body_md=body.strip() + "\n",
    )


@lru_cache(maxsize=1)
def load_texts() -> dict[ConsentPurpose, ConsentText]:
    out: dict[ConsentPurpose, ConsentText] = {}
    for f in sorted(texts_dir().glob("*.md")):
        t = parse(f.read_text(encoding="utf-8"))
        out[t.purpose] = t
    missing = set(ConsentPurpose) - set(out)
    if missing:
        raise RuntimeError(f"missing consent texts: {sorted(m.value for m in missing)}")
    return out
