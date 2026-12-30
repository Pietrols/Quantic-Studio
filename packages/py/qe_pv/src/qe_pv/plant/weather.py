"""From a weather file to arrays, with the question: can this light exist here?

    sun height at the start, the middle and the end of each interval
    impossible   more light than the sun can give at any of the three    -> no result
    doubtful     the light of the clear hours fits better at another time -> a notice with the shift

The limits are those of the BSRN network: docs/sources/entries/pv-weather-checks-2026-12-30.yaml. They were written for means over
one minute. Taking the highest sun of the interval only makes them wider, so good data is not refused.
"""
from datetime import UTC, datetime, timedelta

import numpy as np
from qe_core.solar import zone_of

from qe_pv.adapters.pvlib import models

FINEST = 15  # minutes: finer data is averaged, so that a year stays within the memory of an office computer


class WeatherError(ValueError):
    pass


def _join(step):
    """How many intervals become one, so that it is long enough and still divides the hour. The same for a stored file and for the engine."""
    join = 1
    while step * join < FINEST:
        join += 1
    while join > 1 and 60 % (step * join):
        join += 1
    return join


def _tail(count, step):
    return f". The last {count * step} minutes do not fill an interval and are left out" if count else ""


def _enough(count, join, step):
    """Refuses data that does not fill one interval of the engine. Without this check it would vanish without a word."""
    if count < join:
        raise WeatherError(f"The weather covers {count * step} minutes. At least {join * step} minutes are needed, because finer data is averaged to {join * step} minutes")


def thin(document):
    """The same weather with intervals of at least a quarter of an hour, so that its file stays small."""
    step = document["step_minutes"]
    if step >= FINEST:
        return document
    join = _join(step)
    _enough(len(document["ghi"]), join, step)
    n = len(document["ghi"]) // join * join
    mean = lambda v: [round(float(x), 3) for x in np.asarray(v[:n], dtype=float).reshape(-1, join).mean(axis=1)]  # noqa: E731
    return document | {"step_minutes": step * join, "notes": [*document["notes"], f"Means over {step} minutes were joined to {step * join} minutes" + _tail(len(document["ghi"]) - n, step)], **{k: mean(document[k]) if document[k] else None for k in ("ghi", "dhi", "air_c", "wind_ms")}}


def arrays(document, site):
    """The weather as the engine takes it: starts, hours and values."""
    step = document["step_minutes"]
    values = {k: np.asarray(document[k], dtype=float) if document[k] is not None else None for k in ("ghi", "dhi", "air_c", "wind_ms")}
    join = _join(step)
    if join > 1:
        _enough(len(values["ghi"]), join, step)
        n = len(values["ghi"]) // join * join
        values = {k: v[:n].reshape(-1, join).mean(axis=1) if v is not None else None for k, v in values.items()}
    first = datetime.fromisoformat(document["start_utc"].replace("Z", "+00:00")).astimezone(UTC)
    n = len(values["ghi"])
    if values["wind_ms"] is None:
        values["wind_ms"] = np.zeros(n)
    return {"start": [first + timedelta(minutes=step * join * k) for k in range(n)], "hours": np.full(n, step * join / 60), "zone": zone_of(site["time_zone"]), **values}


def _rise(times, site):
    return np.sin(np.radians(np.maximum(0.0, models.sun(times, site)["height"])))


def check(weather, document, site):
    """Notices about the weather: [(code, severity, text)]. Raises WeatherError for light that cannot exist."""
    start, notes = weather["start"], []
    length = timedelta(hours=float(weather["hours"][0]))
    at = [_rise([t + length * part for t in start], site) for part in (0, 0.5, 1)]
    top = np.max(at, axis=0)
    space = models.outside(start)
    made_up = document["nature"] == "made_up"
    for name, limit in (("ghi", 1.5 * space * top ** 1.2 + 100), ("dhi", 0.95 * space * top ** 1.2 + 50)):
        value = weather[name]
        if value is None:
            continue
        wrong = np.flatnonzero(value > limit)
        if len(wrong):
            k = int(wrong[0])
            height = np.degrees(np.arcsin(top[k]))
            text = (f"{len(wrong)} of {len(start)} intervals hold more light than the sun can give. The first starts at {start[k].astimezone(weather['zone']):%Y-%m-%d %H:%M} local time: {name.upper()} is {value[k]:.0f} W/m2 "
                    f"with the sun at most {height:.0f} degrees high, where {limit[k]:.0f} W/m2 is the limit. Check the time zone of the file, the coordinates and the units")
            if not made_up:
                raise WeatherError(text)
            notes.append(("WEATHER_IMPOSSIBLE", "warning", f"Made-up weather. {text}. The energy is an exercise, not a yield"))
    if not np.any((at[1] > 0) & (weather["ghi"] > 0)):
        raise WeatherError("The weather holds no light while the sun is up: every interval lies at night or has zero GHI. Take a time with daylight, or check the time zone and the column of the light")
    left = len(document["ghi"]) * document["step_minutes"] - round(float(weather["hours"].sum()) * 60)
    if left > 0:
        notes.append(("WEATHER_TAIL", "info", f"The last {left} minutes of the weather do not fill an interval of {round(float(weather['hours'][0]) * 60)} minutes and are left out"))
    if weather["dhi"] is not None and np.any(weather["dhi"] > weather["ghi"] * 1.05 + 20):
        notes.append(("WEATHER_DIFFUSE", "warning", f"In {int(np.sum(weather['dhi'] > weather['ghi'] * 1.05 + 20))} intervals the sky light is larger than all light. It is cut to the whole"))
    shift = _shift(weather, site)
    if shift is not None and abs(shift) >= 25:
        notes.append(("WEATHER_TIME", "warning", f"The light fits the sun best when it is moved by {shift:+d} minutes. Check the time zone of the file and whether its times mark the start or the end of each interval"))
    if document["latitude_deg"] is not None and document["longitude_deg"] is not None:
        a, b = np.radians([document["latitude_deg"], site["latitude_deg"]])
        d = np.radians(document["longitude_deg"] - site["longitude_deg"])
        far = 6371 * np.arccos(np.clip(np.sin(a) * np.sin(b) + np.cos(a) * np.cos(b) * np.cos(d), -1, 1))
        if far > 50:
            notes.append(("WEATHER_PLACE", "warning", f"The weather comes from a place {far:.0f} km away"))
    if document["dhi"] is None:
        notes.append(("WEATHER_SPLIT", "info", "The file has no sky light. It is estimated from the whole light with the correlation of Erbs and others (1982)"))
    if document["wind_ms"] is None:
        notes.append(("WEATHER_WIND", "info", "The file has no wind. The cooling by wind counts as zero"))
    if document["nature"] == "average_days":
        notes.append(("WEATHER_AVERAGE", "warning", "The weather is twelve average days. Clipping, battery and outage results look better than they will be"))
    return notes


def _shift(weather, site):
    """Minutes by which the light should move to fit the sun, or None when there is too little light to tell."""
    ghi, hours = weather["ghi"], float(weather["hours"][0])
    if hours > 1 or ghi.sum() <= 0:
        return None
    middle = [t + timedelta(hours=hours / 2) for t in weather["start"]]
    day = np.array([t.date().toordinal() for t in middle])
    # The brightest quarter of the days: there the clouds disturb the shape least.
    days, where = np.unique(day, return_inverse=True)
    sums = np.bincount(where, ghi)
    best = np.isin(where, np.argsort(sums)[-max(1, len(days) // 4):])
    if best.sum() * hours < 24:
        return None
    pick = np.flatnonzero(best)
    times, light = [middle[k] for k in pick], ghi[pick]
    marks = np.arange(-180, 181, 15)
    score = []
    for m in marks:
        up = _rise([t + timedelta(minutes=int(m)) for t in times], site)
        score.append(np.sum(light * up) / np.sqrt(np.sum(up ** 2)))
    k = int(np.argmax(score))
    if 0 < k < len(marks) - 1:
        a, b, c = score[k - 1:k + 2]
        return int(round(float(marks[k] + 15 * (a - c) / (2 * (a - 2 * b + c)) if a - 2 * b + c else marks[k])))
    return int(marks[k])
