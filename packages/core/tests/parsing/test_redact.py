import json
from pathlib import Path

import pytest

from asli_core.parsing import parse_text
from asli_core.parsing.redact import contains_pii, redact_lines, redact_text

from .fixtures import FIXTURES

SAMPLES = Path(__file__).resolve().parents[4] / (
    "apps/mobile/src/features/ocr/__fixtures__/ocr_samples.json"
)
CASES = json.loads(SAMPLES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_samples(case: dict[str, object]) -> None:
    got = redact_lines(case["lines"], str(case["pincode"]))  # type: ignore[arg-type]
    assert got == case["expected"]
    assert not contains_pii("\n".join(got))


@pytest.mark.parametrize("fx", FIXTURES, ids=[f["name"] for f in FIXTURES])
def test_redaction_does_not_change_parse(fx: dict[str, object]) -> None:
    text = str(fx["text"])
    assert parse_text(redact_text(text, "560034")) == parse_text(text)
