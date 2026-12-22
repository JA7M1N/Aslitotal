"""Evaluate the matcher on eval_set.csv: `make eval-matching`."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from asli_core.domain.normalise import parse_quantity
from asli_core.matching import ListingIn, ProductRef, match

EVAL_SET = Path(__file__).with_name("eval_set.csv")
HARD_KINDS = {"pack", "fat", "flavour"}


@dataclass
class EvalResult:
    confusion: Counter[tuple[str, str]]
    hard_violations: list[str]
    false_autos: list[str]
    missed: list[str]

    @property
    def tp(self) -> int:
        return self.confusion[("1", "auto")]

    @property
    def fp(self) -> int:
        return self.confusion[("0", "auto")]

    @property
    def positives(self) -> int:
        return sum(v for (label, _), v in self.confusion.items() if label == "1")

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / self.positives if self.positives else 0.0


def evaluate(path: Path = EVAL_SET) -> EvalResult:
    confusion: Counter[tuple[str, str]] = Counter()
    hard: list[str] = []
    false_autos: list[str] = []
    missed: list[str] = []
    with path.open(encoding="utf-8") as fh:
        for i, row in enumerate(csv.DictReader(fh)):
            q = parse_quantity(row["quantity"])
            product = ProductRef(
                str(i),
                row["brand"],
                row["name"],
                row["variant"] or None,
                q.net_qty,
                q.unit,
                q.pack_count,
            )
            res = match(ListingIn(row["listing_title"], row["platform_id"]), [product])
            confusion[(row["label"], res.status)] += 1
            desc = f"{row['listing_title']!r} vs {row['brand']} {row['name']} {row['quantity']}"
            if row["label"] == "0" and res.status == "auto":
                false_autos.append(desc)
                if row["kind"] in HARD_KINDS:
                    hard.append(desc)
            if row["label"] == "1" and res.status != "auto":
                missed.append(f"{desc} -> {res.status} {res.score:.2f}")
    return EvalResult(confusion, hard, false_autos, missed)


def main() -> None:
    r = evaluate()
    n = sum(r.confusion.values())
    print(f"pairs: {n}  positives: {r.positives}")
    print(f"auto-match precision: {r.precision:.3f}   recall: {r.recall:.3f}")
    print("\nconfusion (rows = label, cols = matcher status)")
    print(f"{'':>10}{'auto':>8}{'review':>8}{'none':>8}")
    for label, name in (("1", "match"), ("0", "no match")):
        cells = "".join(f"{r.confusion[(label, s)]:>8}" for s in ("auto", "review", "none"))
        print(f"{name:>10}{cells}")
    if r.false_autos:
        print("\nwrong auto-matches:", *r.false_autos, sep="\n  ")
    if r.missed:
        print("\npositives not auto-matched:", *r.missed, sep="\n  ")


if __name__ == "__main__":
    main()
