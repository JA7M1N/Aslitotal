"""Demo: python -m asli_core.optimiser.demo fixtures/cart_bangalore.json

The fixture holds a cart, per-platform prices and the context; fee rules come from
packages/fee-rules. Prints ranked options with fees, nudges and explanations.
"""

from __future__ import annotations

import contextlib
import json
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

from asli_core.domain import PlatformId
from asli_core.fees import NoRuleSet, load_rule_sets, select_rule_set
from asli_core.optimiser import CartLine, CompareContext, PriceQuote, compare
from asli_core.optimiser.types import name, rupees


def run(fixture: dict[str, Any], now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    h, m = (int(x) for x in fixture["local_time"].split(":"))
    ctx = CompareContext(
        pincode=fixture["pincode"],
        city=fixture["city"],
        local_time=time(h, m),
        at=now,
        conditions=frozenset(fixture.get("conditions", [])),
        conditions_unknown=fixture.get("conditions_unknown", True),
        memberships=frozenset(fixture.get("memberships", [])),
        user_flags=frozenset(fixture.get("user_flags", [])),
    )
    observed = now - timedelta(minutes=fixture.get("observed_minutes_ago", 0))
    conf = fixture.get("confidence", 0.9)
    prices: dict[str, dict[str, int]] = fixture["prices"]

    def lookup(pid: str, platform: str) -> PriceQuote | None:
        p = prices.get(pid, {}).get(platform)
        return None if p is None else PriceQuote(p, observed, conf)

    all_sets = load_rule_sets()
    rule_sets = {}
    for p in PlatformId:
        with contextlib.suppress(NoRuleSet):
            rule_sets[p.value] = select_rule_set(all_sets, ctx.fee_context(p.value), now)
    cart = [CartLine(i["product_id"], i["qty"], i.get("title", "")) for i in fixture["items"]]
    res = compare(cart, [p.value for p in PlatformId], rule_sets, ctx, lookup)

    out = [f"Cart of {len(cart)} items at {ctx.pincode}, {fixture['local_time']} IST", ""]
    out += res.explanation + [""]
    for o in res.options:
        label = " + ".join(name(p) for p in o.platforms)
        head = f"#{o.rank}" if o.rank else "--"
        rng = f"{rupees(o.total_min)}–{rupees(o.total_max)}"
        out.append(
            f"{head} {label:<28} {rupees(o.total_expected):>9}  ({rng}, conf {o.confidence:.0%})"
        )
        out += [f"     {line}" for line in o.explanation]
        out += [f"     → {n}" for n in o.nudges]
    out.append("")
    out.append("Rule versions: " + ", ".join(res.rule_versions))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("usage: python -m asli_core.optimiser.demo CART.json", file=sys.stderr)
        return 2
    print(run(json.loads(Path(args[0]).read_text(encoding="utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
