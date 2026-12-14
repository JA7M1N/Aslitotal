"""Golden catalogue import: `python -m app.catalog.import_golden FILE.csv|-`.

CSV columns: brand,name,variant,quantity_text,category,ean. Rows become products with
is_golden=true and a canonical norm_key; re-importing updates rows with the same norm_key.
"""

import asyncio
import csv
import sys
from dataclasses import dataclass, field
from typing import IO, Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.text import key_variant, search_text_for
from app.db.models import Product
from app.db.session import get_engine, get_sessionmaker
from asli_core.domain import new_id
from asli_core.domain.normalise import norm_key, parse_quantity

REQUIRED = ("brand", "name", "variant", "quantity_text", "category", "ean")


@dataclass
class GoldenReport:
    imported: int = 0
    skipped: list[str] = field(default_factory=list)


def golden_rows(fh: IO[str], report: GoldenReport) -> list[dict[str, Any]]:
    reader = csv.DictReader(fh)
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(missing)}")
    reader.fieldnames = header
    rows: dict[str, dict[str, Any]] = {}
    for i, raw in enumerate(reader, start=2):
        brand = (raw["brand"] or "").strip()
        name = (raw["name"] or "").strip()
        variant = (raw["variant"] or "").strip() or None
        try:
            if not brand or not name:
                raise ValueError("brand and name are required")
            q = parse_quantity(raw["quantity_text"] or "")
        except ValueError as exc:
            report.skipped.append(f"line {i}: {exc}")
            continue
        key = norm_key(brand, key_variant(brand, name, variant), q.net_qty, q.unit, q.pack_count)
        rows[key] = {
            "brand": brand,
            "name": name,
            "variant": variant,
            "net_qty": q.net_qty,
            "unit": q.unit,
            "pack_count": q.pack_count,
            "category": (raw["category"] or "").strip() or None,
            "ean": (raw["ean"] or "").strip() or None,
            "is_golden": True,
            "norm_key": key,
            "search_text": search_text_for(brand, name, variant, q.net_qty, q.unit, q.pack_count),
        }
    return list(rows.values())


async def import_golden(session: AsyncSession, fh: IO[str]) -> GoldenReport:
    report = GoldenReport()
    rows = golden_rows(fh, report)
    if rows:
        stmt = insert(Product).values([{"id": new_id(), **r} for r in rows])
        stmt = stmt.on_conflict_do_update(
            index_elements=[Product.norm_key],
            index_where=text("is_golden"),
            set_={
                c: stmt.excluded[c]
                for c in ("brand", "name", "variant", "category", "ean", "search_text")
            },
        )
        await session.execute(stmt)
    report.imported = len(rows)
    return report


async def main(path: str) -> None:
    fh = sys.stdin if path == "-" else open(path, newline="", encoding="utf-8")  # noqa: SIM115, ASYNC230
    try:
        async with get_sessionmaker()() as session, session.begin():
            report = await import_golden(session, fh)
    finally:
        if fh is not sys.stdin:
            fh.close()
        await get_engine().dispose()
    print(f"imported {report.imported} golden products, skipped {len(report.skipped)}")
    for line in report.skipped:
        print(f"  skipped {line}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.catalog.import_golden FILE.csv|-")
    asyncio.run(main(sys.argv[1]))
