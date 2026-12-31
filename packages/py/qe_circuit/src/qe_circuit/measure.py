"""Readings of a step response, from the raw rows."""
from __future__ import annotations

import numpy as np


def crossing_time(t, y, level, rising=True, first=True):
    """Time at which y reaches a level, on the straight line between two rows."""
    above = (y >= level) if rising else (y <= level)
    k = np.flatnonzero(above[1:] & ~above[:-1])
    if above[0] and first:
        return float(t[0])
    if not k.size:
        return None
    k = k[0] if first else k[-1]
    return float(t[k] if y[k + 1] == y[k] else t[k] + (level - y[k]) / (y[k + 1] - y[k]) * (t[k + 1] - t[k]))


def summary(t, y):
    """Least, greatest, last and mean value. The mean is over time, not over rows: rows are closer together where much happens."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    span = t[-1] - t[0]
    return {"minimum": float(y.min()), "maximum": float(y.max()), "mean": float(np.trapezoid(y, t) / span) if span else float(y[-1]), "final": float(y[-1])}


def effective(t, y):
    """Root of the mean square over time. Exact for the straight lines between the rows: the square of a line from a to b has the mean (a*a + a*b + b*b) / 3."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    size, span = float(np.abs(y).max()), t[-1] - t[0]
    if not span or not size:
        return abs(float(y[-1])) if not span else 0.0
    a, b = y[:-1] / size, y[1:] / size
    return size * float(np.sqrt(max(0.0, np.sum((a * a + a * b + b * b) / 3 * np.diff(t)) / span)))


def value_at(t, y, moment):
    """(before, after) at one moment. The two differ only where the signal jumps. None outside the recorded time."""
    if not t[0] <= moment <= t[-1]:
        return None
    first, last = int(np.searchsorted(t, moment, "left")), int(np.searchsorted(t, moment, "right"))
    if last > first:
        return float(y[first]), float(y[last - 1])
    k = first - 1
    value = float(y[k] + (y[k + 1] - y[k]) * ((moment - t[k]) / (t[k + 1] - t[k])))
    return value, value


def step_info(t, y, final=None, start=None, band=0.02):
    """Overshoot in percent, peak time, rise time from 10 to 90 percent, and settling time to a band around the final value.

    Definitions of Ogata, Modern Control Engineering, 4th ed (2002), section 5-3. Times count from the first row. A reading that the
    response does not show is None: no peak above the final value, or never settled.
    """
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    first = y[0] if start is None else start
    last = y[-1] if final is None else final
    size = last - first
    if size == 0:
        return dict.fromkeys(("final", "overshoot_percent", "peak", "peak_time_s", "rise_time_s", "settling_time_s"), None) | {"final": float(last)}
    z = (y - first) / size
    top = int(z.argmax())
    over = z[top] > 1 + 1e-9
    peak_t = float(t[top])
    if over and 0 < top < len(z) - 1 and t[top - 1] < t[top] < t[top + 1]:   # the vertex of the parabola through three rows
        a, b, c = np.polyfit(t[top - 1:top + 2] - t[top], z[top - 1:top + 2], 2)
        if a < 0:
            peak_t, peak_z = float(t[top] - b / (2 * a)), float(c - b * b / (4 * a))
        else:
            peak_z = float(z[top])
    else:
        peak_z = float(z[top])
    low, high = crossing_time(t, z, 0.1), crossing_time(t, z, 0.9)
    outside = np.flatnonzero(np.abs(z - 1) > band)
    if not outside.size:
        settle = 0.0
    elif outside[-1] == len(z) - 1:
        settle = None
    else:
        k = outside[-1]
        edge = 1 + band * np.sign(z[k] - 1)
        settle = float(t[k] + (edge - z[k]) / (z[k + 1] - z[k]) * (t[k + 1] - t[k]) - t[0])
    return {"final": float(last), "overshoot_percent": 100 * (peak_z - 1) if over else 0.0, "peak": first + peak_z * size if over else None,
            "peak_time_s": peak_t - t[0] if over else None, "rise_time_s": high - low if low is not None and high is not None else None, "settling_time_s": settle}
