"""Print fee lines for a platform/subtotal/time:

python -m asli_core.fees.cli --platform blinkit --subtotal 8900 --time 23:30 --pincode 560034
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, time

from asli_core.domain import PlatformId
from asli_core.fees.engine import FeeContext, compute_fees, select_rule_set
from asli_core.fees.loader import load_rule_sets


def _rs(paise: int) -> str:
    return f"₹{paise / 100:,.2f}".replace(".00", "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--platform", required=True, choices=[p.value for p in PlatformId])
    ap.add_argument("--subtotal", required=True, type=int, help="cart subtotal in paise")
    ap.add_argument("--time", default="12:00", help="local IST time HH:MM")
    ap.add_argument("--pincode", default="560034")
    ap.add_argument("--city", default="*")
    ap.add_argument("--conditions", default="", help="comma list: rain,high_demand")
    ap.add_argument("--conditions-unknown", action="store_true")
    ap.add_argument("--membership", action="append", default=[])
    ap.add_argument("--flag", action="append", default=[])
    a = ap.parse_args(argv)

    h, m = (int(x) for x in a.time.split(":"))
    ctx = FeeContext(
        platform_id=PlatformId(a.platform),
        pincode=a.pincode,
        city=a.city,
        local_time=time(h, m),
        conditions=frozenset(c for c in a.conditions.split(",") if c),
        conditions_unknown=a.conditions_unknown,
        memberships=frozenset(a.membership),
        user_flags=frozenset(a.flag),
    )
    rs = select_rule_set(load_rule_sets(), ctx, datetime.now(UTC))
    res = compute_fees(rs, a.subtotal, ctx)
    print(f"{a.platform} {res.rule_set_version}  subtotal {_rs(a.subtotal)}  at {a.time} IST")
    for line in res.lines:
        rng = _rs(line.min) if line.min == line.max else f"{_rs(line.min)}–{_rs(line.max)}"
        flag = "  (assumed)" if line.assumed else ""
        print(
            f"  {line.label:<26} {rng:>14}  expected {_rs(line.expected):>7}  {line.reason}{flag}"
        )
    print(
        f"  {'Fees total':<26} {_rs(res.total_min)}–{_rs(res.total_max)}"
        f"  expected {_rs(res.total_expected)}"
    )
    print(
        f"  Cart total {_rs(a.subtotal + res.total_min)}–{_rs(a.subtotal + res.total_max)}"
        f"  expected {_rs(a.subtotal + res.total_expected)}"
    )
    if not res.meets_min_order:
        print(f"  ! below minimum order {_rs(res.min_order_paise)}")
    for fee_id, gap in res.threshold_gap_paise.items():
        print(f"  add {_rs(gap)} more to avoid {fee_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
