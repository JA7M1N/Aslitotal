"""Import pincodes from CSV (`pincode,city,state,lat,lng`), assigning geohash-5 cluster ids.

Usage: python -m app.location.import_pincodes FILE.csv   (or `-` for stdin)
       make import-pincodes FILE=path.csv
Any CSV with that header works (e.g. an export of the India Post open directory).
Rows are upserted, so re-importing a corrected file updates existing pincodes.
"""

import asyncio
import csv
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import IO, Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Pincode
from app.db.session import get_engine, get_sessionmaker
from asli_core.domain.geo import cluster_id

REQUIRED = ("pincode", "city", "state", "lat", "lng")
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
BATCH = 1000


@dataclass
class ImportReport:
    imported: int = 0
    skipped: int = 0


def parse_rows(fh: IO[str], report: ImportReport) -> Iterator[dict[str, Any]]:
    reader = csv.DictReader(fh)
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ValueError(f"CSV is missing columns: {', '.join(missing)}")
    reader.fieldnames = header
    seen: set[str] = set()
    for raw in reader:
        try:
            pin = (raw["pincode"] or "").strip()
            lat, lng = float(raw["lat"]), float(raw["lng"])
            city, state = (raw["city"] or "").strip(), (raw["state"] or "").strip()
            if not PINCODE_RE.match(pin) or not city or not state or pin in seen:
                raise ValueError
            if not (6.0 <= lat <= 37.5 and 68.0 <= lng <= 97.5):  # India bounding box
                raise ValueError
        except (TypeError, ValueError):
            report.skipped += 1
            continue
        seen.add(pin)
        yield {
            "pincode": pin,
            "city": city,
            "state": state,
            "lat": lat,
            "lng": lng,
            "cluster_id": cluster_id(lat, lng),
        }


def _batches(rows: Iterable[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    batch: list[dict[str, Any]] = []
    for row in rows:
        batch.append(row)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


async def import_pincodes(session: AsyncSession, fh: IO[str]) -> ImportReport:
    report = ImportReport()
    for batch in _batches(parse_rows(fh, report), BATCH):
        stmt = insert(Pincode).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Pincode.pincode],
            set_={c: stmt.excluded[c] for c in ("city", "state", "lat", "lng", "cluster_id")},
        )
        await session.execute(stmt)
        report.imported += len(batch)
    return report


async def main(path: str) -> None:
    fh = sys.stdin if path == "-" else open(path, newline="", encoding="utf-8")  # noqa: SIM115, ASYNC230
    try:
        async with get_sessionmaker()() as session, session.begin():
            report = await import_pincodes(session, fh)
    finally:
        if fh is not sys.stdin:
            fh.close()
        await get_engine().dispose()
    print(f"imported {report.imported} pincodes, skipped {report.skipped} invalid rows")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.location.import_pincodes FILE.csv|-")
    asyncio.run(main(sys.argv[1]))
