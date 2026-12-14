import time
import uuid

from asli_core.domain import new_id, uuid7


def test_uuid7_version_and_variant() -> None:
    u = uuid7()
    assert u.version == 7
    assert u.variant == uuid.RFC_4122


def test_uuid7_timestamp_close_to_now() -> None:
    ms = uuid7().int >> 80
    assert abs(ms - time.time_ns() // 1_000_000) < 1000


def test_uuid7_sortable_across_milliseconds() -> None:
    a = uuid7()
    time.sleep(0.002)
    b = uuid7()
    assert str(a) < str(b)


def test_new_id_is_string_uuid() -> None:
    s = new_id()
    assert uuid.UUID(s).version == 7
    assert len({new_id() for _ in range(1000)}) == 1000
