"""Merge independent interval means and grid-state events without interpolation."""

import argparse
import csv
import io
import json
from pathlib import Path

from .resources import Resource, digest, instant, parse


def read_series(text, fields):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    expected = ["start", "end", *fields]
    if reader.fieldnames != expected:
        raise ValueError("Expected columns " + ",".join(expected))
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("Invalid column count")
        start, end = instant(row["start"]), instant(row["end"])
        if end <= start or (rows and start != rows[-1][1]):
            raise ValueError("Nonpositive interval, gap or overlap")
        rows.append((start, end, [row[k] for k in fields]))
        if len(rows) > 40000:
            raise ValueError("Input interval limit exceeded")
    if not rows:
        raise ValueError("Empty source series")
    return rows


def align(weather, demand, availability, metadata):
    """Strict equal coverage, split at the union of UTC boundaries, preserve means."""
    parts = [
        ("ghi_wm2", "dni_wm2", "dhi_wm2", "air_c"),
        ("demand_kw", "critical_kw"),
        ("grid",),
    ]
    sources = [weather, demand, availability]
    series = [read_series(raw, keys) for raw, keys in zip(sources, parts, strict=True)]
    start, end = series[0][0][0], series[0][-1][1]
    if any(rows[0][0] != start or rows[-1][1] != end for rows in series):
        raise ValueError("Sources must cover the same period")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["start", "end", *(k for keys in parts for k in keys)])
    indexes = [0, 0, 0]
    while start < end:
        active = [rows[i] for rows, i in zip(series, indexes, strict=True)]
        stop = min(r[1] for r in active)
        writer.writerow(
            [start.isoformat(), stop.isoformat(), *(v for r in active for v in r[2])]
        )
        indexes = [i + int(r[1] == stop) for i, r in zip(indexes, active, strict=True)]
        start = stop
    provenance = {
        "method": "union of boundaries; piecewise constant means",
        "output_sha256": digest(out.getvalue().encode()),
        "source_sha256": dict(
            zip(
                ("weather", "demand", "availability"),
                (digest(raw.encode()) for raw in sources),
                strict=True,
            )
        ),
    }
    resource = Resource.model_validate(
        {**metadata, "csv_text": out.getvalue(), "alignment": provenance}
    )
    parse(resource)
    return resource


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("weather", "demand", "availability", "metadata", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = align(
        args.weather.read_text(),
        args.demand.read_text(),
        args.availability.read_text(),
        json.loads(args.metadata.read_text()),
    )
    if not result.redistribute or not result.cache:
        parser.error("Resource permissions do not allow writing a portable resource")
    with args.out.open("x") as target:
        target.write(result.model_dump_json(indent=2))
