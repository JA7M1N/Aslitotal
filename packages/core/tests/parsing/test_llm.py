from types import SimpleNamespace
from typing import Any

import pytest

from asli_core.parsing.llm import LLMCheckout, llm_parse, to_parsed

RAW = {
    "platform_id": "zepto",
    "items": [{"title": "Amul Taaza 500 ml", "qty": 2, "line_total_paise": 5400}],
    "item_total_paise": 5400,
    "fees": [
        {"fee_type": "delivery", "label_raw": "Delivery fee", "amount_paise": 3000, "waived": True},
        {"fee_type": "weird", "label_raw": "Mystery", "amount_paise": 200, "waived": False},
    ],
    "discounts": [{"label_raw": "Coupon", "amount_paise": 100}],
    "grand_total_paise": 5500,
    "membership_hint": None,
}


class FakeMessages:
    def __init__(self, result: Any = None, exc: Exception | None = None) -> None:
        self.result, self.exc, self.calls = result, exc, []  # type: list[dict[str, Any]]

    async def parse(self, **kw: Any) -> Any:
        self.calls.append(kw)
        if self.exc:
            raise self.exc
        return self.result


def fake_client(**kw: Any) -> Any:
    return SimpleNamespace(messages=FakeMessages(**kw))


def test_to_parsed_rechecks_consistency_and_clamps_types() -> None:
    out = to_parsed(LLMCheckout.model_validate(RAW))
    assert out.method == "llm"
    assert out.fees[1].fee_type == "other"
    assert out.fees_charged_paise == 200
    assert out.consistency_ok  # 5400 + 200 - 100
    assert out.confidence == 0.75


def test_to_parsed_inconsistent_low_confidence() -> None:
    out = to_parsed(
        LLMCheckout.model_validate({**RAW, "grand_total_paise": 9999, "platform_id": "x"})
    )
    assert not out.consistency_ok and out.confidence == 0.3 and out.platform_id is None


async def test_llm_parse_sends_only_given_text() -> None:
    resp = SimpleNamespace(stop_reason="end_turn", parsed_output=LLMCheckout.model_validate(RAW))
    client = fake_client(result=resp)
    out = await llm_parse("Item total 54\nTo pay 55", client=client)
    assert out is not None and out.grand_total_paise == 5500
    call = client.messages.calls[0]
    assert call["messages"] == [{"role": "user", "content": "Item total 54\nTo pay 55"}]
    assert call["output_format"] is LLMCheckout
    assert call["model"] == "claude-opus-5-5"


@pytest.mark.parametrize(
    "kw",
    [
        {"result": SimpleNamespace(stop_reason="refusal", parsed_output=None)},
        {"exc": RuntimeError("network")},
    ],
)
async def test_llm_parse_failures_return_none(kw: dict[str, Any]) -> None:
    assert await llm_parse("x", client=fake_client(**kw)) is None


async def test_disabled_without_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PARSER_LLM_FALLBACK", raising=False)
    assert await llm_parse("x") is None
