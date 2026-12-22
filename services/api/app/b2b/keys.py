"""B2B API keys: random, shown once, stored as SHA-256 hashes."""

import hashlib
import secrets

PREFIX = "asli_b2b_"


def new_key() -> str:
    return PREFIX + secrets.token_urlsafe(30)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def key_prefix(key: str) -> str:
    return key[: len(PREFIX) + 3]
