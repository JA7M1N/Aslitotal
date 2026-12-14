"""UUIDv7 generation (RFC 9562). Python 3.12 has no uuid.uuid7, so we build it here."""

import os
import time
import uuid


def uuid7() -> uuid.UUID:
    """Time-ordered UUIDv7: 48-bit unix ms timestamp, version 7, RFC variant, 74 random bits."""
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")  # 80 bits; 74 used
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76  # version
    value |= ((rand >> 62) & 0xFFF) << 64  # rand_a (12 bits)
    value |= 0b10 << 62  # variant
    value |= rand & ((1 << 62) - 1)  # rand_b (62 bits)
    return uuid.UUID(int=value)


def new_id() -> str:
    """UUIDv7 as a string, the entity id format used across the system."""
    return str(uuid7())
