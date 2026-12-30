"""Phase 4 offline inputs. Every record describes a half-open interval."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

# A limit of the model, not of a standard: see docs/learning/solar-design-checks.md for the error against the interval length.
MAX_INTERVAL_S = 3600


def digest(value):
    raw = (
        value
        if isinstance(value, bytes)
        else json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )
    return hashlib.sha256(raw).hexdigest()


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=False,
        str_min_length=1,
        allow_inf_nan=False,
    )


class Alignment(Record):
    method: Literal["union of boundaries; piecewise constant means"]
    source_sha256: dict[
        Literal["weather", "demand", "availability"],
        Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")],
    ]
    output_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]

    @model_validator(mode="after")
    def complete(self):
        if len(self.source_sha256) != 3:
            raise ValueError("Alignment requires all three source hashes")
        return self


class Resource(Record):
    supplier: str
    revision: str
    grid: str
    elevation_m: FiniteFloat
    licence: str
    read: bool
    cache: bool
    redistribute: bool
    timezone: str
    csv_text: str = Field(max_length=8_000_000)
    alignment: Alignment | None = None

    @model_validator(mode="after")
    def rights(self):
        if not self.read:
            raise ValueError("Resource licence does not permit reading")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown reporting timezone") from exc
        return self


class Interval(Record):
    start: datetime
    end: datetime
    ghi: FiniteFloat = Field(ge=0)
    dni: FiniteFloat = Field(ge=0)
    dhi: FiniteFloat = Field(ge=0)
    air_c: FiniteFloat
    demand_kw: FiniteFloat = Field(ge=0)
    critical_kw: FiniteFloat = Field(ge=0)
    grid: bool
    quality: Literal["measured", "estimated", "synthetic", "unknown"] | None = None

    @property
    def hours(self):
        return (self.end - self.start).total_seconds() / 3600


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Include UTC Z or explicit offset in timestamps")
    return dt.astimezone(UTC)


def parse(resource):
    if (
        resource.alignment
        and digest(resource.csv_text.encode()) != resource.alignment.output_sha256
    ):
        raise ValueError(
            "Aligned CSV changed; regenerate or remove alignment provenance"
        )
    reader = csv.DictReader(
        io.StringIO(resource.csv_text.lstrip("\ufeff")), strict=True
    )
    header = reader.fieldnames or []
    units = "kwh" if "demand_kwh" in header else "kw"
    required = {
        "start",
        "end",
        "ghi_wm2",
        "dni_wm2",
        "dhi_wm2",
        "air_c",
        "demand_" + units,
        "critical_" + units,
        "grid",
    }
    tagged = "quality" in header
    if tagged:
        required.add("quality")
    if set(header) != required or len(header) != len(required):
        raise ValueError(
            "Use exactly these interval columns: " + ", ".join(sorted(required))
        )
    rows = []
    for line, r in enumerate(reader, 2):
        try:
            if None in r or None in r.values() or r["grid"] not in ("0", "1"):
                raise ValueError("Check column count and grid (0 or 1)")
            start, end = instant(r["start"]), instant(r["end"])
            if not 0 < (end - start).total_seconds() <= MAX_INTERVAL_S:
                raise ValueError(
                    "Interval must be positive and at most one hour. The sun is taken at the middle of each interval, "
                    "so a daily mean would be calculated as if it all fell at noon"
                )
            if rows and start != rows[-1].end:
                raise ValueError("Gap, overlap or duplicate time")
            scale = (end - start).total_seconds() / 3600 if units == "kwh" else 1
            row = Interval(
                start=start,
                end=end,
                ghi=r["ghi_wm2"],
                dni=r["dni_wm2"],
                dhi=r["dhi_wm2"],
                air_c=r["air_c"],
                grid=r["grid"],
                quality=r["quality"] if tagged else None,
                demand_kw=float(r["demand_" + units]) / scale,
                critical_kw=float(r["critical_" + units]) / scale,
            )
            if row.critical_kw > row.demand_kw:
                raise ValueError("Critical demand exceeds total")
            rows.append(row)
            if len(rows) > 40000:
                raise ValueError("At most 40000 intervals per run")
        except ValueError as exc:
            raise ValueError(f"CSV row {line}: {exc}") from exc
    if not rows:
        raise ValueError("Missing intervals")
    metadata = {
        "raw_sha256": digest(resource.csv_text.encode()),
        "canonical_sha256": digest(
            [r.model_dump(mode="json", exclude_none=True) for r in rows]
        ),
        "intervals": len(rows),
        "start": rows[0].start.isoformat(),
        "end": rows[-1].end.isoformat(),
        "columns": header,
        "alignment": resource.alignment.model_dump() if resource.alignment else None,
    }
    if tagged:
        quality_hours = {}
        for row in rows:
            quality_hours[row.quality] = quality_hours.get(row.quality, 0.0) + row.hours
        metadata["quality_hours"] = quality_hours
    return rows, metadata


def hour_boundary(t, zone):
    """Next local hour or offset transition, always advancing in UTC."""
    local = t.astimezone(zone)
    end = t + timedelta(
        hours=1,
        minutes=-local.minute,
        seconds=-local.second,
        microseconds=-local.microsecond,
    )
    # Offset transitions can occur before the next wall-clock hour.
    if end.astimezone(zone).utcoffset() != local.utcoffset():
        low, high = t, end
        while high - low > timedelta(microseconds=1):
            mid = low + (high - low) // 2
            if mid.astimezone(zone).utcoffset() == local.utcoffset():
                low = mid
            else:
                high = mid
        return high
    return end
