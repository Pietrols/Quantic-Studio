"""What the instruments of a circuit show: read from a run over time, from the point of rest, or from the answer over frequency (WP-6.26).

A real multimeter waits until the reading stands still and then averages over a while. Here the same is done with the rows of a run:
the last whole periods count when the signal repeats, and the last tenth of the run when it does not. So the beginning of the run,
where coils and capacitors still find their place, does not disturb the reading.

    mean       X  = 1/T integral x dt               direct part, "DC" on a multimeter
    effective  Xe = sqrt(1/T integral x^2 dt)       with its direct part, "AC + DC true RMS"
    active     P  = 1/T integral v i dt
    apparent   S  = Ve Ie
    factor     PF = P / S                           cos(phi) only when both are pure sines
"""
from __future__ import annotations

import math

import numpy as np

from .circuit import studies
from .circuit.system import short
from .errors import CircuitError
from .measure import effective, summary, value_at
from .rules import engineering
from .study import failed, record_result

HALF_POWER = 10 * math.log10(0.5)      # -3.01 dB: the voltage is 1 / sqrt(2) of the greatest, and a resistor gets half the power
SAME = 0.01                            # two periods count as equal within one percent
STILL = 1e-6                           # a change below this part of the value is the calculation and not the signal
NOTHING = 1e-9                         # a mean or a swing below this part of the size is rounding and shown as 0
FEW = 40                               # rows in a period below which straight lines between them cost more than 0.2 percent of a sine
FLAT = 3.0                             # decibel per decade at the edge of the range above which a greatest value there is none
UNIT = {"V": "volt", "A": "ampere", "W": "watt", "Hz": "hertz", "1": "1", "dB": "dB", "deg": "deg"}


def _row(name, value, unit, of=""):
    text = "none" if value is None else engineering(value, "watt").replace("W", "VA") if unit == "VA" else engineering(value, UNIT[unit]) if unit not in ("1", "deg") else f"{value:.4g}" + (" deg" if unit == "deg" else "")
    return {"name": name, "of": of, "value": value, "unit": unit, "text": text}


def _cut(t, y, a, b):
    """The rows from a to b, with both ends on the line between their neighbours. At a jump the later value begins and the earlier one ends."""
    first, last = np.searchsorted(t, a, "right"), np.searchsorted(t, b, "left")
    return np.concatenate([[a], t[first:last], [b]]), np.concatenate([[value_at(t, y, a)[1]], y[first:last], [value_at(t, y, b)[0]]])


def rises(t, y, level, margin, most=2000):
    """Times at which y climbs through a level. It must come from below `level - margin` and go above `level + margin`, so ripple counts once."""
    side = np.where(y > level + margin, 1, np.where(y < level - margin, -1, 0))
    at = np.flatnonzero(side)
    ups = np.flatnonzero((side[at][1:] == 1) & (side[at][:-1] == -1))[-most:]
    out = []
    for low, high in zip(at[ups], at[ups + 1], strict=True):
        k = low + np.flatnonzero(y[low:high] < level)[-1]                       # the last row below the level
        out.append(float(t[k] + (level - y[k]) / (y[k + 1] - y[k]) * (t[k + 1] - t[k])))
    return out


def window(t, y):
    """(state, start, stop, frequency): the part of a run that an instrument reads.

    "repeats": whole periods from the second half of the run, at least one, when the last two periods are equally long.
    "steady" or "moving": the last tenth of the run, by whether the signal still changes there.
    """
    begin, end = float(t[0]), float(t[-1])
    if end <= begin:
        return "steady", begin, end, None
    late = y[np.searchsorted(t, (begin + end) / 2):]
    low, high, size = float(late.min()), float(late.max()), float(np.abs(late).max())
    swing = high - low
    if swing > STILL * size:
        ups = rises(t, y, (low + high) / 2, 0.1 * swing)
        if len(ups) > 2 and abs((ups[-1] - ups[-2]) - (ups[-2] - ups[-3])) <= SAME * (ups[-1] - ups[-2]):
            period = ups[-1] - ups[-2]
            k = len(ups) - 2
            while k > 0 and ups[k - 1] >= (begin + end) / 2 and abs(ups[k] - ups[k - 1] - period) <= SAME * period:
                k -= 1
            before, last = (effective(*_cut(t, y, a, b)) for a, b in ((ups[-3], ups[-2]), (ups[-2], ups[-1])))
            return "repeats" if abs(before - last) <= SAME * last else "moving", ups[k], ups[-1], (len(ups) - 1 - k) / (ups[-1] - ups[k])
    a = end - 0.1 * (end - begin)
    tail = _cut(t, y, a, end)[1]
    return "steady" if np.ptp(tail) <= max(SAME * np.ptp(y), STILL * size) else "moving", a, end, None


def _product(t, v, i):
    """Mean of v i over time, exact for straight lines between the rows, like measure.effective. So P is never greater than S."""
    a, b, c, d = v[:-1], v[1:], i[:-1], i[1:]
    return float(np.sum((2 * a * c + 2 * b * d + a * d + b * c) / 6 * np.diff(t)) / (t[-1] - t[0]))


def _over_time(part, ports, t, columns):
    rows, faces, states, note, few = [], [], [], "", False
    common, spans = None, []
    if part.type == "power_meter":           # both paths over the same periods: those of the voltage, or of the current when the voltage stands still
        common = window(t, columns["v"])
        if common[3] is None and (other := window(t, columns["i"]))[3] is not None:
            common = other
    for port, unit in ports:
        state, a, b, hertz = common or window(t, columns[port])
        tt, yy = _cut(t, columns[port], a, b) if b > a else (t[-1:], columns[port][-1:])
        size = effective(tt, yy)

        def clean(value, size=size):
            return value if abs(value) > NOTHING * size else 0.0
        s, of = summary(tt, yy), port if part.type == "oscilloscope" else {"v": "voltage", "i": "current"}[port] if part.type == "power_meter" else ""
        mean, swing = clean(s["mean"]), clean(s["maximum"] - s["minimum"])
        rows += [_row("Mean", mean, unit, of), _row("Effective", size, unit, of), _row("Peak to peak", swing, unit, of)]
        if hertz is not None:
            rows.append(_row("Frequency", hertz, "Hz", of))
            few = few or len(tt) < FEW * (b - a) * hertz
        states.append(state)
        spans.append((a, b))
        plain = hertz is None or swing < 0.05 * abs(mean)
        name = f"{port}: " if part.type == "oscilloscope" else ""
        if part.type != "power_meter":
            faces.append(name + (engineering(mean, UNIT[unit]) if plain else f"{engineering(size, UNIT[unit])} eff"))
            if not plain and not name:
                faces.append(engineering(hertz, "hertz"))
    if part.type == "power_meter":
        a, b = spans[0]
        if b > a:
            (tt, vv), (_, ii) = _cut(t, columns["v"], a, b), _cut(t, columns["i"], a, b)
            active, apparent = _product(tt, vv, ii), effective(tt, vv) * effective(tt, ii)
        else:
            active = float(columns["v"][-1] * columns["i"][-1])
            apparent = abs(active)
        factor = active / apparent if apparent > 0 else None
        rows = [_row("Active power", active, "W"), _row("Apparent power", apparent, "VA"), _row("Power factor", factor, "1"), *rows]
        faces = [engineering(active, "watt"), f"PF {factor:.3g}" if factor is not None else "PF none"]
    if "moving" in states:
        note = "The signal still changes from one period to the next, or does not repeat twice. Run longer for a reading that stands still"
    elif few:
        note = f"Fewer than {FEW} recorded points in a period. A smaller largest step gives a closer reading"
    return {"state": "moving" if "moving" in states else "repeats" if "repeats" in states else "steady", "window_s": [min(a for a, _ in spans), max(b for _, b in spans)], "rows": rows, "face": faces, "note": note}


def _ports(part):
    return [(name, unit) for name, unit in getattr(part, "shows", {}).items() if unit != "W"]


def _head(part):
    return {"element": part.path, "type": part.type, "title": part.title}


def over_time(parts, reader):
    """Readings of all instruments of a run, from the raw rows. `reader` is a WaveformReader."""
    out, index = [], {s["source"]: k + 1 for k, s in enumerate(reader.header["signals"])}
    if not reader.header["rows"]:
        return []
    for part in parts:
        ports = [(name, unit) for name, unit in _ports(part) if f"{part.path}.{name}" in index]
        if ports:
            data = reader.read(columns=[0, *(index[f"{part.path}.{name}"] for name, _ in ports)])
            out.append(_head(part) | _over_time(part, ports, data[:, 0], {name: data[:, k + 1] for k, (name, _) in enumerate(ports)}))
    return out


def at_rest(parts, points):
    """Readings of all instruments at the point of rest. `points` is values.points of the operating point."""
    out, value = [], {p["source"]: p["value"] for p in points}
    for part in parts:
        shows = getattr(part, "shows", {})
        rows = [_row({"p": "Power", "v": "Voltage", "i": "Current"}.get(name, "Voltage"), value[f"{part.path}.{name}"], unit, name if part.type == "oscilloscope" else "") for name, unit in shows.items()]
        if rows:
            face = [r for r in rows if r["unit"] == "W"] or rows
            out.append(_head(part) | {"state": "rest", "window_s": None, "rows": rows, "face": [(f"{r['of']}: " if r["of"] else "") + r["text"] for r in face], "note": ""})
    return out


def corners(f, size_db, phase, finer):
    """(greatest dB, its Hz, [corner]) of a curve. `finer(a, b)` gives (f, dB, phase) for a closer look between two frequencies.

    A corner frequency is where the size is 3.01 dB below its greatest value, the nearest one on each side of it. A curve that still
    climbs at the edge of the range has its greatest value somewhere else, so no corner is given then.
    """
    top = int(np.argmax(size_db))
    decades = np.log10(f)
    found = []
    for step, side in ((-1, "lower"), (1, "upper")):
        edge = top == (0 if step == 1 else len(f) - 1)
        if edge and len(f) > 1 and abs((size_db[top] - size_db[top + step]) / (decades[top] - decades[top + step])) > FLAT:
            continue
        k = top
        while 0 <= k + step < len(f) and size_db[k + step] > size_db[top] + HALF_POWER:
            k += step
        if not 0 <= k + step < len(f):
            continue
        g, d, p = finer(*sorted((f[k], f[k + step])))
        level = size_db[top] + HALF_POWER
        j = next((j for j in range(len(g) - 1) if (d[j] - level) * (d[j + 1] - level) <= 0 and d[j] != d[j + 1]), None)
        if j is not None:
            part = (level - d[j]) / (d[j + 1] - d[j])
            found.append({"side": side, "frequency_hz": float(g[j] * (g[j + 1] / g[j]) ** part), "phase_deg": float(p[j] + part * (p[j + 1] - p[j]))})
    return float(size_db[top]), float(f[top]), found


def bode(model, temperature=27.0):
    """The Bode plotters of a circuit: a result in the CC-24 form, study "ac"."""
    try:
        return _bode(model, temperature)
    except CircuitError as exc:
        return failed(model, "ac", exc)


def _bode(model, temperature):
    b = studies.Bench(model, temperature)
    plotters = [p for p in b.system.parts if p.type == "bode_plotter"]
    if not plotters:
        raise CircuitError("NO_INSTRUMENT", "This study needs a Bode plotter in the circuit, joined to the input and the output", b.ir["model_id"], "elements", "model")
    notes = []
    if not any(getattr(p, "phasor", None) and p.phasor() for p in b.system.parts):
        drives = [p for p in b.system.parts if p.type == "signal_generator"] or [p for p in b.system.parts if p.type == "voltage_source"]
        if len(drives) != 1:
            raise CircuitError("NO_DRIVE", f"The circuit has {len(drives) or 'no'} sources that could give the test signal. Set ac = 1 at the one that feeds the input", plotters[0].path, "in")
        name = short(drives[0].path)
        drives[0].p["ac"] = 1.0
        notes.append({"code": "DRIVE_CHOSEN", "message": f"{name} gave the test signal, because no source has a value for ac", "severity": "info", "element_ref": {"element_type": "element", "element_id": drives[0].path, "field": "ac"}})
    b.probes = [studies.Probe(b.system, p.path, name, name) for p in plotters for name in ("in", "out", "com")]
    respond, z, how = studies.response(b)
    out, working, points = [], b.explain(z, after=False), 0
    for n, part in enumerate(plotters):
        def answer(f, part=part, n=n):
            given, got, com = respond(f)[:, 3 * n:3 * n + 3].T
            given, got = given - com, got - com
            if not np.abs(given).min() > 0:
                raise CircuitError("NO_DRIVE", "The input of the Bode plotter gets no test signal, so there is nothing to compare the output with", part.path, "in")
            ratio = got / given
            if not np.abs(ratio).max() > 0:
                raise CircuitError("NO_ANSWER", "The output of the Bode plotter gets nothing at any frequency", part.path, "out")
            with np.errstate(divide="ignore"):
                return np.maximum(20 * np.log10(np.abs(ratio)), -400.0), np.degrees(np.unwrap(np.angle(ratio)))
        f = np.array(studies.frequencies(part.p["start"], part.p["stop"], int(part.p["points_per_decade"])))
        size, phase = answer(f)
        points += len(f)

        def finer(a, c, answer=answer):
            g = np.geomspace(a, c, 41)
            d, p = answer(g)
            return g, d, p
        top, at, found = corners(f, size, phase, finer)
        # The closer look counts its angles from its own first row; the curve decides on the turn.
        for c in found:
            near = float(np.interp(math.log(c["frequency_hz"]), np.log(f), phase))
            c["phase_deg"] += 360 * round((near - c["phase_deg"]) / 360)
        rows = [_row("Greatest size", top, "dB"), _row("at", at, "Hz"), *(r for c in found for r in (_row(f"{c['side'].capitalize()} corner frequency", c["frequency_hz"], "Hz"), _row(f"Phase at the {c['side']} corner", c["phase_deg"], "deg")))]
        note = "" if found else "No corner frequency in this range: the curve stays within 3 dB, or its greatest value lies outside. Choose a wider range"
        out.append(_head(part) | {"state": "frequency", "window_s": None, "rows": rows, "face": [f"{engineering(c['frequency_hz'], 'hertz')} at -3 dB" for c in found] or [f"{top:.4g} dB"], "note": note,
                                  "curve": {"frequency_hz": f.tolist(), "decibel": size.tolist(), "phase_deg": phase.tolist()}, "corners": found})
        working.append({"title": short(part.path), "equation": "size = 20 log10 |v(out) / v(in)|, corner where size = greatest - 3.01 dB", "substituted": f"greatest = {top:.6g} dB at {engineering(at, 'hertz')}",
                        "result": ", ".join(f"{c['side']} corner {c['frequency_hz']:.6g} Hz" for c in found) or "no corner in the range"})
    return record_result(model, "ac", "complete", notes, ir=b.ir, values={"instruments": out}, solver={"method": "complex linear equations", "way": how, "points": points}, working=working,
                         fidelity=[*b.fidelity, *([] if b.system.linear else [studies.SMALL])])


__all__ = ["at_rest", "bode", "corners", "over_time", "rises", "window"]
