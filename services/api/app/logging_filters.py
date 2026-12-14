"""Log scrubbing: never log raw coordinates (round them to 3 dp)."""

import logging
import re

# Matches lat=/lng=/lon= query or key=value pairs with a decimal number.
_COORD_RE = re.compile(r"(?P<key>\b(?:lat|lng|lon|latitude|longitude)=)(?P<val>-?\d+(?:\.\d+)?)")


def scrub_coordinates(text: str) -> str:
    return _COORD_RE.sub(lambda m: f"{m['key']}{round(float(m['val']), 3)}", text)


class CoordinateScrubFilter(logging.Filter):
    """Rewrites a record's message and args so coordinates appear rounded to 3 dp."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = scrub_coordinates(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                scrub_coordinates(a) if isinstance(a, str) else a for a in record.args
            )
        return True


def install_log_scrubbing() -> None:
    flt = CoordinateScrubFilter()
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error", "app"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, CoordinateScrubFilter) for f in logger.filters):
            logger.addFilter(flt)
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, CoordinateScrubFilter) for f in handler.filters):
            handler.addFilter(flt)
