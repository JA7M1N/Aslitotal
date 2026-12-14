from asli_core import __version__
from asli_core.domain import PLATFORM_IDS, PlatformId, is_platform_id


def test_eight_platforms_fixed() -> None:
    assert len(PLATFORM_IDS) == 8
    assert PLATFORM_IDS[0] == "blinkit"
    assert PlatformId("dmart_ready") is PlatformId.DMART_READY


def test_is_platform_id() -> None:
    assert is_platform_id("zepto")
    assert not is_platform_id("swiggy")


def test_version() -> None:
    assert __version__ == "0.1.0"
