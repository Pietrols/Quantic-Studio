"""The study beside the meter of a real plant: how far apart are they, and in which hours?

    both on the same clock           only intervals that both have, the meter averaged over the interval of the study
    difference                       sum of (calculated - measured) / sum of measured
    spread, hour by hour             root of the mean square of the differences / mean of the measured power
    hours apart                      sun in the calculation, nothing on the meter: outage, fault, or a meter that failed

A typical year has no real dates. Then only the months can be compared, and part of the difference is simply another year. Both sides must
cover the month whole. A February of 28 days beside one of 29 is stretched by 29 / 28.
"""
from calendar import monthrange
from datetime import UTC, datetime, timedelta

import numpy as np


class MeasuredError(ValueError):
    pass


def _time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _means(profile, start, step, count):
    """Mean kW of the meter in each interval of the study; nan where it does not cover the whole interval."""
    first, own, kw = _time(profile["start_utc"]), profile["step_minutes"] * 60, np.asarray(profile["kw"], dtype=float)
    edges = np.concatenate([[0], np.cumsum(kw) * own])
    at = (start - first).total_seconds() + step * np.arange(count + 1)
    total = np.interp(at, np.arange(len(edges)) * own, edges)
    inside = (at[:-1] >= -1e-6) & (at[1:] <= len(kw) * own + 1e-6)
    return np.where(inside, np.diff(total) / step, np.nan)


def _typical_days(times, power, seconds):
    """{month 1 to 12: mean kWh of one day} of the months that a typical year covers whole.

    A file that starts at midnight in Greenwich ends some hours into the January of the next year in local time. Those hours belong to the
    same typical January, so the parts of one month are counted together.
    """
    kwh, covered, parts = {}, {}, {}
    for t, x in zip(times, power, strict=True):
        kwh[t.month], covered[t.month] = kwh.get(t.month, 0.0) + float(x) * seconds / 3600, covered.get(t.month, 0) + seconds
        parts[t.year, t.month] = parts.get((t.year, t.month), 0) + seconds
    full = {}
    for (year, month), held in parts.items():
        days = monthrange(year, month)[1]
        if held > days * 86400 / 2:
            full[month] = full.get(month, 0) + days * 86400
    return {m: kwh[m] * 86400 / covered[m] for m in kwh if m in full and abs(covered[m] - full[m]) <= 3700}


def _by_month(times, power, seconds):
    """{year and month: (kWh, days)} of the months that the data covers whole. An hour may be missing where clocks change."""
    kwh, covered, length = {}, {}, {}
    for t, x in zip(times, power, strict=True):
        key = t.strftime("%Y-%m")
        kwh[key], covered[key] = kwh.get(key, 0.0) + float(x) * seconds / 3600, covered.get(key, 0) + seconds
        length[key] = monthrange(t.year, t.month)[1]
    return {k: (kwh[k], length[k]) for k in kwh if abs(covered[k] - length[k] * 86400) <= 3700}


def compare(series, profile, zone, real_dates):
    """`series`: hours of a result. `zone`: time zone for the months. `real_dates`: the weather is that of the same days as the meter."""
    start, step = _time(series["start_utc"]), series["step_minutes"] * 60
    calculated = np.maximum(0, np.array([v if v is not None else 0 for v in series["columns"]["meter_kw"]], dtype=float))
    hours, count = step / 3600, len(calculated)
    months = lambda first, n, seconds: [(first + timedelta(seconds=seconds * (k + 0.5))).astimezone(zone) for k in range(n)]  # noqa: E731
    if real_dates:
        measured = _means(profile, start, step, count)
        both = np.isfinite(measured)
        if both.sum() * hours < 24:
            raise MeasuredError("The meter and the weather of this study share less than one day. Weather and meter must cover the same dates")
        keys = np.array([t.strftime("%Y-%m") for t in months(start, count, step)])
        rows = [{"month": m, "calculated_kwh": float(calculated[own].sum() * hours), "measured_kwh": float(measured[own].sum() * hours), "hours": float(own.sum() * hours)} for m in sorted(set(keys[both])) for own in [both & (keys == m)]]
        c, m = calculated[both], measured[both]
        if m.sum() <= 0:
            raise MeasuredError("The meter shows no energy in the time that both cover")
        apart = (c > 0.1 * calculated.max()) & (m < 0.01 * calculated.max())
        good = ~apart
        hourly = {"mean_measured_kw": float(m.mean()), "spread_percent": float(100 * np.sqrt(np.mean((c - m) ** 2)) / m.mean()), "correlation": float(np.corrcoef(c, m)[0, 1]) if c.std() > 0 and m.std() > 0 else None, "hours_apart": float(apart.sum() * hours),
                  "lost_when_apart_kwh": float(c[apart].sum() * hours), "difference_without_percent": float(100 * (c[good].sum() - m[good].sum()) / m[good].sum()) if m[good].sum() > 0 else None,
                  "days_apart": sorted({t.strftime("%Y-%m-%d") for t, x in zip(np.array(months(start, count, step), dtype=object)[both], apart, strict=True) if x})[:60]}
        covered = float(both.sum() * hours)
    else:
        first, own = _time(profile["start_utc"]), profile["step_minutes"] * 60
        kw = np.asarray(profile["kw"], dtype=float)
        meter, typical = _by_month(months(first, len(kw), own), kw, own), _typical_days(months(start, count, step), calculated, step)
        if not meter:
            raise MeasuredError("The meter covers no whole month, so it cannot stand beside a typical year")
        if not typical:
            raise MeasuredError("The study covers no whole month, so it cannot stand beside a meter of other dates. Use weather of a whole month at least, or weather of the same dates as the meter")
        rows = [{"month": k, "calculated_kwh": float(typical[int(k[5:])] * days), "measured_kwh": float(kwh), "hours": 24.0 * days} for k, (kwh, days) in sorted(meter.items()) if int(k[5:]) in typical]
        if not rows:
            raise MeasuredError("The study and the meter have no whole month of the same name")
        hourly, covered = None, sum(r["hours"] for r in rows)
    a, b = (sum(r[k] for r in rows) for k in ("calculated_kwh", "measured_kwh"))
    if b <= 0:
        raise MeasuredError("The meter shows no energy in the time that both cover")
    return {"schema_version": "1.0.0", "same_dates": real_dates, "hours": covered, "calculated_kwh": a, "measured_kwh": b, "difference_percent": 100 * (a - b) / b, "months": rows, "hourly": hourly}
