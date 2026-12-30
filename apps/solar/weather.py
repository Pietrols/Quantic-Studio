"""Can this light exist? Every interval is checked against the sun before a study uses it.

    sun height at the start, the middle and the end of each interval
    impossible   more light than the sun can give at any of the three, or beam light at night  -> no result
    doubtful     GHI is not DNI x cos(zenith) + DHI                                            -> a notice

Limits: Long and Dutton, BSRN Global Network recommended QC tests, V2.0, see docs/sources/entries/pv-weather-checks-2026-12-30.yaml.
They were written for one-minute means. Taking the highest sun of the interval only makes them wider, so good data is not refused.
"""

import numpy as np
import pandas as pd
import pvlib

NIGHT_DNI = 10.0  # W/m2: the "extremely rare" limit for direct light with the sun at or below the horizon


def heights(rows, study):
    """Cosine of the apparent zenith, never negative, at start, middle and end: shape (3, intervals)."""
    start = pd.DatetimeIndex([r.start for r in rows])
    end = pd.DatetimeIndex([r.end for r in rows])
    middle = start + (end - start) / 2
    values = []
    for times in (start, middle, end):
        sun = pvlib.solarposition.spa_python(
            times,
            study.latitude,
            study.longitude,
            altitude=study.altitude_m,
            pressure=study.pressure_pa,
            temperature=np.array([r.air_c for r in rows]),
            delta_t=study.delta_t_s,
            atmos_refract=study.refraction_deg,
        )
        values.append(sun.apparent_zenith.to_numpy())
    zenith = np.array(values)
    return np.maximum(0.0, np.cos(np.deg2rad(zenith))), zenith


def check(rows, study):
    """Notices about the weather. Raises ValueError for light that cannot exist."""
    mu, zenith = heights(rows, study)
    top = mu.max(axis=0)
    ghi, dni, dhi = (
        np.array([getattr(r, k) for r in rows]) for k in ("ghi", "dni", "dhi")
    )
    space = pvlib.irradiance.get_extra_radiation(
        pd.DatetimeIndex([r.start for r in rows])
    ).to_numpy()
    limits = {
        "GHI": (ghi, 1.5 * space * top**1.2 + 100),
        "DHI": (dhi, 0.95 * space * top**1.2 + 50),
        "DNI": (dni, np.where(top > 0, space, NIGHT_DNI)),
    }
    made_up = np.array([r.quality == "synthetic" for r in rows])
    impossible = np.zeros(len(rows), dtype=bool)
    first = None
    for name, (value, limit) in limits.items():
        wrong = value > limit
        impossible |= wrong
        if first is None and np.any(wrong & ~made_up):
            i = int(np.flatnonzero(wrong & ~made_up)[0])
            first = (i, name, value[i], limit[i])
    notices = []
    if first:
        i, name, value, limit = first
        height = 90 - zenith[:, i].min()
        place = (
            f"{height:.0f} degrees above the horizon"
            if height > 0
            else f"{-height:.0f} degrees below the horizon"
        )
        count = int(np.sum(impossible & ~made_up))
        raise ValueError(
            f"Impossible weather in {count} of {len(rows)} intervals. The first is {rows[i].start.isoformat()}: {name} is {value:.0f} W/m2 "
            f"with the sun at most {place}, where {limit:.0f} W/m2 is the limit. Check the time zone of the file, the coordinates and the units"
        )
    if np.any(impossible):
        notices.append(
            f"{int(impossible.sum())} of {len(rows)} intervals are declared synthetic and hold more light than the sun can give there. The energy is an exercise, not a yield."
        )
    # Simpson's rule over the interval. The middle decides which tolerance applies.
    total = dni * (mu[0] + 4 * mu[1] + mu[2]) / 6 + dhi
    tolerance = np.where(zenith[1] < 75, 0.08, 0.15)
    ratio = np.divide(ghi, total, out=np.ones_like(ghi), where=total > 0)
    compared = (total > 50) & (zenith[1] < 93)
    # Light in only one of the two places: the sum is small, but GHI is not.
    doubtful = (compared & (np.abs(ratio - 1) > tolerance)) | (
        (total <= 50) & (ghi > 50 * 1.15)
    )
    if np.any(doubtful):
        gap = np.where(doubtful, np.abs(ghi - total), 0)
        i = int(np.argmax(gap))
        notices.append(
            f"In {int(doubtful.sum())} of {len(rows)} intervals GHI does not match DNI x cos(zenith) + DHI within 8 % (15 % with a low sun). "
            f"The largest gap is at {rows[i].start.isoformat()}: {ghi[i]:.0f} against {total[i]:.0f} W/m2. Check the time stamps and the source."
        )
    return notices
