"""Weather from files: EnergyPlus EPW, TMY3, PVGIS, NSRDB, a plain CSV, or twelve monthly means.

Every source marks time in its own way. Here all become means over equal intervals with the UTC start of the first one:

    EPW     hours 1 to 24 in local standard time, the mark is the end        -> pvlib already gives the start
    TMY3    local standard time, the mark is the end                          -> one hour back
    PVGIS   UTC, a satellite picture some minutes after the hour              -> the picture becomes the middle of the interval
    NSRDB   the mark is the middle                                            -> half an interval back

The months of a typical year come from different years. They are all moved into 2025, a year without a leap day.
"""
import csv
import io
import json
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib
from qe_core.solar import zone_of

from .library import FileProblem
from .models import outside, split_global, sun

YEAR = 2025
NAMES = {"ghi": ("ghi", "ghi_wm2", "global", "gh", "globhor", "g(h)", "global horizontal"), "dhi": ("dhi", "dhi_wm2", "diffuse", "dh", "diffhor", "gd(h)"), "air_c": ("air_c", "temp_air", "tair", "t_amb", "temperature", "t2m", "temp", "ambient"),
         "wind_ms": ("wind_ms", "wind_speed", "wind", "ws10m", "windvel", "ws"), "time": ("time", "timestamp", "date", "datetime", "start", "time(utc)")}
STEPS = (1, 5, 10, 15, 20, 30, 60)


def read_weather(name, text, identifier, options=None):
    """A weather document. `options` for a plain CSV: time_zone, mark (start, middle, end)."""
    options = options or {}
    head = text.lstrip("\ufeff")[:3000]
    if head.upper().startswith("LOCATION,"):
        return _epw(name, text, identifier)
    if re.search(r"time\(UTC\)", head) or '"tmy_hourly"' in head:
        return _pvgis(name, text, identifier)
    if head.startswith("Source,Location ID") or "NSRDB" in head[:400]:
        return _nsrdb(name, text, identifier)
    if "GHI (W/m^2)" in head:
        return _tmy3(name, text, identifier)
    return _table(name, text, identifier, options)


def _with_path(text, suffix, read):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"weather{suffix}"
        path.write_text(text.lstrip("\ufeff"), encoding="utf-8")
        try:
            return read(str(path))
        except Exception as exc:
            raise FileProblem(f"The file could not be read: {exc}") from exc


def _document(identifier, name, source, nature, place, index, shift_minutes, frame, notes, typical):
    """`index`: the marks in the file; `shift_minutes` leads from a mark to the start of its interval."""
    marks = index.tz_convert("UTC")
    if typical:
        # The rows of a typical year stand in the order of the calendar, whatever year each month comes from. So the row number is the time.
        if len(index) != 8760:
            raise FileProblem(f"A typical year has 8760 hours and this file has {len(index)}")
        moved = pd.date_range(index[0].replace(year=YEAR), periods=8760, freq="h")
        if np.sum(moved.month != index.month) > 48:
            raise FileProblem("The months of the typical year are not in order from January to December")
        marks = moved.tz_convert("UTC")
    if len(marks) < 2:
        raise FileProblem("The file holds fewer than two intervals")
    gaps = np.diff(marks.as_unit("s").asi8) / 60
    step = float(gaps[gaps > 0].min()) if np.any(gaps > 0) else 0.0
    if step not in STEPS:
        raise FileProblem(f"The interval is {step:g} minutes. Use 1, 5, 10, 15, 20, 30 or 60 minutes")
    wrong = np.flatnonzero(np.abs(gaps - step) > 0.01)
    if len(wrong):
        raise FileProblem(f"Gap, overlap or duplicate time after {marks[wrong[0]].isoformat()}. The intervals must follow each other")
    start = marks[0] + pd.Timedelta(minutes=shift_minutes if shift_minutes != "back" else -step)
    lists = {}
    for key in ("ghi", "dhi", "air_c", "wind_ms"):
        values = frame.get(key)
        if values is None:
            if key in ("ghi", "air_c"):
                raise FileProblem(f"The file has no column for {'global light' if key == 'ghi' else 'air temperature'}")
            lists[key] = None
            continue
        values = np.asarray(values, dtype=float)
        bad = np.flatnonzero(~np.isfinite(values))
        if len(bad):
            raise FileProblem(f"{key}: no number at {marks[bad[0]].isoformat()} and {len(bad) - 1} more. Fill the gaps before the import")
        lists[key] = [round(float(v), 3) for v in (np.maximum(values, 0) if key in ("ghi", "dhi") else values)]
    lat, lon, high = place
    return {"schema_version": "1.0.0", "kind": "weather", "id": identifier, "name": name[:200], "source": source[:2000], "nature": nature, "latitude_deg": lat, "longitude_deg": lon, "altitude_m": high,
            "start_utc": start.isoformat().replace("+00:00", "Z"), "step_minutes": int(step), **lists, "notes": notes}


def _column(frame, name):
    return frame[name].to_numpy(dtype=float) if name in frame else None


def _epw(name, text, identifier):
    data, meta = _with_path(text, ".epw", lambda p: pvlib.iotools.read_epw(p))
    missing = data["ghi"] >= 9999
    if missing.any():
        raise FileProblem(f"{int(missing.sum())} hours have no global light (code 9999)")
    return _document(identifier, name, f"EPW file, {meta['city']}, {meta['data_type']}", "typical_year", (meta["latitude"], meta["longitude"], meta["altitude"]), data.index, 0,
                     {"ghi": _column(data, "ghi"), "dhi": _column(data, "dhi"), "air_c": _column(data, "temp_air"), "wind_ms": _column(data, "wind_speed")}, [], True)


def _tmy3(name, text, identifier):
    data, meta = _with_path(text, ".csv", lambda p: pvlib.iotools.read_tmy3(p, map_variables=True))
    # The last mark, 24:00 on 31 December, belongs to the hour before midnight.
    index = data.index - pd.Timedelta(hours=1)
    return _document(identifier, name, f"TMY3 file, {meta['Name']}", "typical_year", (meta["latitude"], meta["longitude"], meta["altitude"]), index, 0,
                     {"ghi": _column(data, "ghi"), "dhi": _column(data, "dhi"), "air_c": _column(data, "temp_air"), "wind_ms": _column(data, "wind_speed")}, [], True)


def _pvgis(name, text, identifier):
    typical = "tmy_hourly" in text[:3000] or "month,year" in text[:3000]
    if text.lstrip("\ufeff").lstrip().startswith("{"):
        raw = json.loads(text)
        rows = raw["outputs"].get("tmy_hourly")
        if rows is None:
            raise FileProblem("Only the typical year of PVGIS can be read as JSON. Take the CSV form for hourly series")
        place, offset = raw["inputs"]["location"], raw["inputs"]["location"].get("irradiance time offset", 0.0)
        lat, lon, high = place["latitude"], place["longitude"], place.get("elevation")
        header, table = list(rows[0]), [list(r.values()) for r in rows]
    else:
        lines = text.lstrip("\ufeff").splitlines()
        first = next(k for k, line in enumerate(lines) if re.match(r"time(\(UTC\))?,", line))
        top = {m[1].strip().lower(): float(m[2]) for line in lines[:first] if (m := re.match(r"(.+?)(?:\s*\(.*\))?:\s*(-?[\d.]+)\s*$", line))}
        lat, lon, high = top.get("latitude"), top.get("longitude"), top.get("elevation")
        offset = top.get("irradiance time offset", 0.0)
        header = lines[first].split(",")
        table = []
        for line in lines[first + 1:]:
            if not re.match(r"\d{8}:\d{4},", line):
                break
            table.append(line.split(","))
    marks = pd.DatetimeIndex([datetime.strptime(r[0], "%Y%m%d:%H%M").replace(tzinfo=UTC) for r in table])
    values = {h: np.array([float(r[k]) for r in table]) for k, h in enumerate(header) if k}
    notes = []
    if "G(h)" in values:
        frame = {"ghi": values["G(h)"], "dhi": values.get("Gd(h)")}
    elif {"Gb(i)", "Gd(i)"} <= set(values):
        if abs(top.get("slope", 0.0)) > 1e-6:
            raise FileProblem("This PVGIS series was made for a tilted plane. Ask PVGIS for slope 0, so that the light on the ground is known")
        frame = {"ghi": values["Gb(i)"] + values["Gd(i)"] + values.get("Gr(i)", 0), "dhi": values["Gd(i)"]}
    else:
        raise FileProblem("Ask PVGIS for the light components: the file has only the sum on a plane")
    if abs(marks[0].minute) > 0 and not offset:
        offset = marks[0].minute / 60
        marks = marks - pd.Timedelta(minutes=marks[0].minute)
    step = 60
    return _document(identifier, name, "PVGIS, European Commission, Joint Research Centre", "typical_year" if typical else "satellite", (lat, lon, high), marks, offset * 60 - step / 2, frame | {"air_c": values.get("T2m"), "wind_ms": values.get("WS10m")}, notes, typical)


def _nsrdb(name, text, identifier):
    data, meta = _with_path(text, ".csv", lambda p: pvlib.iotools.read_nsrdb_psm4(p, map_variables=True))
    step = float(np.median(np.diff(data.index.as_unit("s").asi8))) / 60
    middle = data.index[0].minute * 2 == step
    return _document(identifier, name, f"NSRDB, NREL, {meta.get('Source', 'PSM')}", "satellite", (meta.get("latitude"), meta.get("longitude"), meta.get("altitude")), data.index, -step / 2 if middle else 0,
                     {"ghi": _column(data, "ghi"), "dhi": _column(data, "dhi"), "air_c": _column(data, "temp_air"), "wind_ms": _column(data, "wind_speed")}, [], "tmy" in text[:3000].lower())


def _rows(text, names, needed, wish, options):
    """(marks in UTC, {column: values}, shift) of a table with a header. Times with Z or an offset, or local times of the given zone."""
    sample = text.lstrip("\ufeff")
    try:
        dialect = csv.Sniffer().sniff(sample[:4000], delimiters=",;\t")
    except csv.Error as exc:
        raise FileProblem("This is not a table with commas, semicolons or tabs") from exc
    rows = list(csv.reader(io.StringIO(sample), dialect))
    header = [h.strip().lower() for h in rows[0]]
    where = {key: next((k for k, h in enumerate(header) if h in words), None) for key, words in names.items()}
    if any(where[k] is None for k in needed):
        raise FileProblem(f"The first line must name the columns: {wish}")
    zone = zone_of(options.get("time_zone") or "UTC")
    marks, values = [], {k: [] for k in names if k != "time" and where[k] is not None}
    comma = dialect.delimiter != ","
    for number, row in enumerate(rows[1:], 2):
        if not any(c.strip() for c in row):
            continue
        try:
            t = datetime.fromisoformat(row[where["time"]].strip())
            marks.append((t if t.tzinfo else t.replace(tzinfo=zone)).astimezone(UTC))
            for k, column in values.items():
                cell = row[where[k]].strip()
                column.append(float(cell.replace(",", ".") if comma else cell))
        except (ValueError, IndexError) as exc:
            raise FileProblem(f"Line {number} cannot be read: {exc}. Times look like 2025-01-31T14:00") from exc
    if len(marks) < 2:
        raise FileProblem("The table holds fewer than two intervals")
    step = (marks[1] - marks[0]).total_seconds() / 60
    return marks, {k: np.array(v) for k, v in values.items()}, {"start": 0, "middle": -step / 2, "end": -step}[options.get("mark") or "start"]


def _table(name, text, identifier, options):
    marks, values, back = _rows(text, NAMES, ("time", "ghi", "air_c"), "time, ghi, air_c, and if you have them dhi and wind_ms", options)
    return _document(identifier, name, options.get("source") or f"Table {name}", options.get("nature") or "measured", (None, None, None), pd.DatetimeIndex(marks), back, values, [], False)


def read_profile(name, text, identifier, options):
    """A demand profile from a table with the columns time and kw."""
    marks, values, back = _rows(text, {"time": NAMES["time"], "kw": ("kw", "demand_kw", "load_kw", "load", "demand", "power", "power_kw")}, ("time", "kw"), "time and kw", options)
    # The same checks of the time axis as for weather. The demand travels in the place of the light, which may not be negative either.
    if np.any(values["kw"] < 0):
        raise FileProblem("The demand must not be negative")
    d = _document(identifier, name, options.get("source") or "Table of the user", "measured", (None, None, None), pd.DatetimeIndex(marks), back, {"ghi": values["kw"], "air_c": np.zeros(len(marks))}, [], False)
    return {k: d[k] for k in ("schema_version", "id", "name", "source", "start_utc", "step_minutes")} | {"kind": "profile", "kw": d["ghi"]}


def average_days(name, identifier, site, monthly_ghi_kwh_m2, monthly_air_c, daily_range_k):
    """A year of twelve average days from monthly sums, when nothing better is known.

    The shape of the day follows the ratio of Collares-Pereira and Rabl (1979). Every day of a month is the same, so there are no dull
    and no bright days: clipping and a battery look better than they will be.
    """
    zone = zone_of(site["time_zone"])
    first = datetime(YEAR, 1, 1, tzinfo=zone).astimezone(UTC)
    start = [first + timedelta(hours=k) for k in range(8760)]
    middle = [t + timedelta(minutes=30) for t in start]
    place = sun(middle, site)
    local = [t.astimezone(zone) for t in middle]
    month, day = np.array([t.month - 1 for t in local]), np.array([t.timetuple().tm_yday for t in local])
    up = np.sin(np.radians(np.maximum(place["height"], 0)))
    ghi = np.zeros(8760)
    for d in range(1, 366):
        own = np.flatnonzero(day == d)
        if not up[own].any():
            continue
        # r = pi/24 (a + b cos w) (cos w - cos ws) / (...). The last two factors are the height of the sun, so only a + b cos w is needed.
        noon = own[np.argmax(up[own])]
        angle = np.radians(15) * (own - noon)
        length = np.sum(up[own] > 0) * np.radians(15) / 2  # hour angle of sunset
        a, b = 0.409 + 0.5016 * np.sin(length - 1.047), 0.6609 - 0.4767 * np.sin(length - 1.047)
        ghi[own] = np.maximum(0, (a + b * np.cos(angle)) * up[own])
    for m in range(12):
        own = month == m
        if monthly_ghi_kwh_m2[m] < 0 or (monthly_ghi_kwh_m2[m] > 0 and ghi[own].sum() <= 0):
            raise FileProblem(f"Month {m + 1} cannot have {monthly_ghi_kwh_m2[m]} kWh/m2")
        ghi[own] *= monthly_ghi_kwh_m2[m] * 1000 / ghi[own].sum() if ghi[own].sum() > 0 else 0
    ceiling = outside(middle) * up
    if np.any(ghi > 1.0 * ceiling + 50):
        raise FileProblem("One of the months has more light than reaches the edge of the air there. Check the unit: kWh/m2 for the whole month")
    clock = np.array([t.hour + t.minute / 60 for t in local])
    air = np.array(monthly_air_c, dtype=float)[month] + daily_range_k / 2 * np.cos((clock - 15) / 24 * 2 * np.pi)
    dhi = split_global(ghi, place["zenith"], middle)
    return {"schema_version": "1.0.0", "kind": "weather", "id": identifier, "name": name[:200], "source": "Twelve average days from monthly sums that the user gave", "nature": "average_days", "latitude_deg": site["latitude_deg"], "longitude_deg": site["longitude_deg"],
            "altitude_m": site["altitude_m"], "start_utc": first.isoformat().replace("+00:00", "Z"), "step_minutes": 60, "ghi": [round(float(v), 2) for v in ghi], "dhi": [round(float(v), 2) for v in dhi], "air_c": [round(float(v), 2) for v in air], "wind_ms": None,
            "notes": ["Every day of a month is the same. Clipping, battery and outage results look better than they will be"]}
