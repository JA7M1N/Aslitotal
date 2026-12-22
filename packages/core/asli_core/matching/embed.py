"""Sentence embeddings for candidate retrieval (pgvector cosine top-k).

Default encoder: a multilingual MiniLM-class model (384 dims), loaded once per worker process,
when the optional `embeddings` extra is installed (`uv sync --extra embeddings`) and
MATCHING_ENCODER=minilm. Otherwise a deterministic hashing encoder (character n-grams, 384 dims)
is used: weaker semantically, but dependency-free and good enough as a recall booster, since
every candidate is re-scored by the rules in fuzzy.py anyway.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, Protocol

from asli_core.domain.normalise import norm_title

DIM = 384
MINILM_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
log = logging.getLogger(__name__)


class Encoder(Protocol):
    name: str

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


def _normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec


class HashingEncoder:
    """Character 3-gram + word hashing into DIM buckets, L2-normalised."""

    name = "hashing-v1"

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * DIM
        t = norm_title(text)
        grams = [t[i : i + 3] for i in range(max(0, len(t) - 2))] + [f"w:{w}" for w in t.split()]
        for g in grams:
            h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
            vec[h % DIM] += -1.0 if (h >> 63) & 1 else 1.0
        return _normalise(vec)

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]


class SentenceTransformerEncoder:
    def __init__(self, model: str = MINILM_MODEL) -> None:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

        self.name = model
        self._model: Any = SentenceTransformer(model)

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        out = self._model.encode(list(texts), normalize_embeddings=True)
        return [list(map(float, v)) for v in out]


@lru_cache
def get_encoder() -> Encoder:
    """Loaded once per process."""
    choice = os.environ.get("MATCHING_ENCODER", "hashing")
    if choice == "minilm":
        try:
            return SentenceTransformerEncoder(os.environ.get("MATCHING_MODEL", MINILM_MODEL))
        except Exception:
            log.warning("MiniLM encoder unavailable; falling back to hashing", exc_info=True)
    return HashingEncoder()


def product_text(brand: str, name: str, variant: str | None, quantity: str) -> str:
    return " ".join(p for p in (brand, name, variant or "", quantity) if p)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))
