"""Studies of a circuit. Each takes a model and gives a result in the CC-24 form; faults become diagnostics, never exceptions.

    operating_point   rest             transient   over time          noise      random currents of the parts at rest
    dc_sweep          rest, again      ac          small sine         fourier    harmonics of the last periods of a run
    sweep             any study for a list of values                  tolerance  the same for random values within tolerance
"""
from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np

from qe_circuit.arguments import KINDS, checked, number
from qe_circuit.base import show
from qe_circuit.compile import compile_model, make_part
from qe_circuit.digital.values import NUMBER
from qe_circuit.errors import CircuitError
from qe_circuit.study import failed, record_result
from qe_circuit.waveforms import WaveformWriter

from .devices import Device
from .mixed import Mixed
from .parts import Source
from .solve import factor
from .solve import operating_point as rest
from .system import Now, System, short
from .transient import Transient

UNITS = {"v": "V", "i": "A", "power": "W"}
SHAFT = {"v": "rad/s", "i": "N*m", "power": "W"}         # of parts whose first terminal is a shaft
LIMIT = 200_000          # most points of a sweep, a frequency list or a tolerance study


class SmallNow(Now):
    """Readings for a small sine: every value is a complex amplitude."""

    def __init__(self, system, z, w, matrix):
        self.system, self.z, self.w, self.matrix = system, np.append(z, 0.0), w, matrix
        self.dz, self.flow = 1j * w * self.z, None

    def v(self, a, b=None):
        return complex(self.z[self.index[a]] - (self.z[self.index[b]] if b else 0.0))

    def rate(self, a, b):
        return complex(self.dz[self.index[a]] - self.dz[self.index[b]])

    def x(self, name):
        return complex(self.z[self.index[name]])

    def source(self, part):
        return part.phasor()


class Probe:
    def __init__(self, system, path, port, label):
        self.port, self.label, self.unit = port, label, UNITS.get(port, "V")
        self.level = None
        if system.logic:
            of_logic = next((p for p in system.logic.parts if p.path == path), None)
            pin = next((p for p in system.parts if p.path == path and hasattr(p, "node") and port == "d"), None)
            if port == "node" and path in system.logic.nodes:
                self.level = system.logic.nodes[path]
            elif of_logic is not None and port in of_logic.terminals:
                self.level = of_logic.at.get(port) or False
            elif pin is not None:
                self.level = pin.node or False
            if self.level is not None:
                self.unit, self.source, self.part, self.node = "1", f"{path}.{port}", None, None
                return
        self.node, self.part = None, None
        if port == "node":
            self.node, self.source = system.node[path], f"{path}.v"
            self.unit = SHAFT["v"] if path in system.turning else "V"
            return
        self.part = next((p for p in system.parts if p.path == path), None)
        if self.part is None:
            raise CircuitError("MISSING_LINK", f"There is no part {short(path)!r} to read", path, port, "record")
        self.source, self.shown = f"{path}.{port}", None
        # What an instrument shows comes before its terminals: channel 1 is read against com, not against ground.
        if port in getattr(self.part, "shows", ()) and hasattr(self.part, "reads"):
            self.shown, self.unit = self.part.reads, self.part.shows[port]
        elif port in self.part.terminals:
            self.node, self.unit = system.index[path][port], (SHAFT if self.part.terminals[port] == "rotational" else UNITS)["v"]
        elif port not in UNITS:
            raise CircuitError("MISSING_LINK", f"{short(path)} has no reading {port!r}; it has v, i, power and its terminals {', '.join(self.part.terminals)}", path, port, "record")
        elif next(iter(self.part.terminals.values()), "") == "rotational":
            self.unit = SHAFT[port]

    def __call__(self, now):
        if self.level is not None:
            return NUMBER.get(self.level.value, 0.5) if self.level else 0.5
        if self.node is not None:
            return now.z[self.node]
        now.of(self.part)
        if self.shown:
            return self.shown(self.port, now)
        a, b = [*self.part.terminals, None][:2] if len(self.part.terminals) != 2 else tuple(self.part.terminals)
        if self.port == "power":
            return now.system.power(self.part, now)
        if self.port == "v":
            return now.v(a, b)
        i = small_current(self.part, now) if isinstance(now, SmallNow) else self.part.current(now)
        if i is None:
            raise CircuitError("NO_READING", f"{short(self.part.path)} has no current reading; put an ammeter in series", self.part.path, self.port, "record")
        return i


def small_current(part, now):
    if not isinstance(part, Device):
        return part.current(now)
    system = now.system
    idx = system.places[system.devices.index(part)]
    g, c = now.matrix[part.path]
    n = len(idx)
    out = sum((g[k] + 1j * now.w * c[k]) * now.z[idx[k]] for k in range(n))
    if part.type == "opamp":
        out = now.v("p", "n") / part.p["input_resistance"]
    return out


class Line:
    """A signal of the block side."""

    def __init__(self, item, signal, k, wide):
        tail = f"[{k + 1}]" if wide else ""
        self.port, self.label, self.unit = "signal", item["label"] + tail, item["unit"]
        self.source, self.signal, self.k = f"{signal['path']}.{signal['port']}{tail}", item["signal"], k if wide else None

    def __call__(self, now):
        v = now.lines()[self.signal]
        return v if self.k is None else v[self.k]


class Bench:
    """A compiled circuit with its equations and what it records. `mixed` allows signals and ideal switches."""

    def __init__(self, model, temperature=27.0, changes=(), mixed=False):
        model = with_changes(model, changes)
        self.ir = compile_model(model)
        if self.ir["blocks"] and not mixed:
            raise CircuitError("MIXED_MODEL", "This study takes circuits without signal blocks; a run over time takes both", self.ir["blocks"][0]["path"], "type")
        apply_fields(self.ir, changes)
        self.system = System(self.ir, temperature)
        if self.system.logic and not mixed:
            raise CircuitError("MIXED_MODEL", "This study takes circuits without logic; a run over time takes both", self.ir["model_id"], "elements", "model")
        if self.system.switching and not mixed:
            raise CircuitError("SWITCHED_MODEL", "This study looks at one point of rest, and a circuit with ideal switches has none that stays. Use a run over time, or the averaged model of the converter.",
                               self.system.switching[0].path, "type")
        self.mixed = bool(self.system.switching or self.system.signals or self.system.logic)
        self.begin = float(self.ir["solver"].get("start_s", 0.0))          # the instant of every point of rest
        self.probes = self._probes()
        self.fidelity = sorted({p.fidelity for p in self.system.parts if p.fidelity})

    def _probes(self):
        s, rows = self.system, []
        for r in self.ir["record"]:
            if "probe" in r:
                rows.append(Probe(s, *r["probe"], r["label"]))
            else:
                signal = self.ir["signals"][r["signal"]]
                rows += [Line(r, signal, k, signal["width"] > 1) for k in range(signal["width"])]
        plain = not rows
        for name, k in s.node.items() if plain else ():
            if k < s.size:
                rows.append(Probe(s, name, "node", s.name(k)))
        known = {p.source for p in rows}
        for part in s.parts:
            if plain and part.type in ("voltage_source", "signal_generator", "current_sensor"):
                rows.append(Probe(s, part.path, "i", f"i({short(part.path)})"))
            # An instrument is always read, also beside a list of its own: that is what it was placed for.
            for port in getattr(part, "shows", ()):
                if f"{part.path}.{port}" not in known:
                    rows.append(Probe(s, part.path, port, f"{short(part.path)}.{port}" if part.type == "oscilloscope" else f"{port}({short(part.path)})"))
        if len(rows) > 2000:
            raise CircuitError("TOO_MANY_SIGNALS", "The circuit has more than 2000 readings; choose some with 'record'", self.ir["model_id"], "record", "model")
        return rows

    def read(self, z, rate=None, t=None, after=True):
        now = Now(self.system, z, rate, self.begin if t is None else t, after)
        return [float(p(now)) for p in self.probes]

    def rest(self, z=None, used=None, t=None, check=True):
        s = self.system
        if check:
            s.check_structure()
        z, used, how = rest(s, t=self.begin if t is None else t, after=False, z=z, used=used)
        return z, used, how

    def small(self, z, used):
        """(G, C) of small changes around a point of rest, and the slopes of each device."""
        s, n = self.system, self.system.size
        if s.linear:
            return s.G[:n, :n], s.C[:n, :n], {}
        _, _, gx, cx, _, _ = s.load(z, used)
        slopes = {}
        values = z.tolist()
        for part, idx, u in zip(s.devices, s.places, used, strict=True):
            _, g, _, c, _, _ = part.load([values[k] for k in idx], u, 0.0)
            slopes[part.path] = g[: len(idx)], (c or [0.0] * len(idx))[: len(idx)]
        return (s.G + gx)[:n, :n], (s.C + cx)[:n, :n], slopes

    def explain(self, z, rate=None, t=None, title="at rest", after=True):
        now, out = Now(self.system, z, rate, self.begin if t is None else t, after), []
        for part in self.system.parts:
            text = part.explain(now.of(part))
            if text:
                out.append({"title": title, "element": part.path, "equation": text[0], "substituted": text[1], "result": text[2]})
        return out

    def remarks(self, z, rate=None, t=0.0, after=True):
        """Warnings of parts whose model does not hold at these values."""
        now, out = Now(self.system, z, rate, t, after), []
        for part in self.system.parts:
            found = part.remark(now.of(part))
            if found:
                out.append({"code": found[0], "message": f"{short(part.path)}: {found[1]}", "severity": "warning", "element_ref": {"element_type": "element", "element_id": part.path, "field": "model"}})
        return out

    def balance(self, z, used, t):
        """The largest sum of currents at a node: how well the first law of Kirchhoff holds."""
        s = self.system
        i = s.load(z, used)[0] if not s.linear else 0.0
        f = (s.G @ z + i + s.driven(t, False))[: s.voltages]
        k = int(np.argmax(np.abs(f))) if len(f) else 0
        return {"title": "check", "equation": "sum of currents at every node = 0", "substituted": f"{s.voltages} nodes" + (f", worst at {s.name(k)}" if len(f) else ""),
                "result": f"largest remainder {np.abs(f).max(initial=0.0):.2g} A"}


def with_changes(model, changes):
    """Values of named parameters. Fields of parts are set after compiling."""
    names = [(t, v) for t, v in changes if "." not in t]
    if not names:
        return model
    model = copy.deepcopy(model)
    known = {p["name"]: p for p in model.get("parameters", [])}
    for target, value in names:
        if target not in known:
            raise CircuitError("UNKNOWN_TARGET", f"There is no parameter {target!r}. A field of a part is written part.field, such as R1.resistance", target, "parameters", "model")
        known[target]["value"] = float(value)
    return model


def apply_fields(ir, changes):
    parts = {p["path"]: p for p in ir["parts"]}
    root = next(iter(parts), "main/").split("/")[0]
    for target, value in changes:
        if "." not in target:
            continue
        name, _, field = target.rpartition(".")
        part = parts.get(name) or parts.get(f"{root}/{name}")
        if part is None or field not in part["parameters"]:
            raise CircuitError("UNKNOWN_TARGET", f"There is no field {target!r}" + (f"; {name} has: {', '.join(part['parameters'])}" if part else ""), name, field)
        if isinstance(part["parameters"][field], (str, list)) and part["parameters"][field] not in ("inf", "-inf"):
            raise CircuitError("UNKNOWN_TARGET", f"{target} is not a number", name, field)
        part["parameters"][field] = float(value)
        spec = type(make_part(part)).P[field]
        if (spec.above is not None and value <= spec.above) or (spec.low is not None and value < spec.low) or (spec.high is not None and value > spec.high) or not math.isfinite(value):
            raise CircuitError("FIELD_VALUE", f"{field}: {value:g} is outside the allowed values", part["path"], field)


takes = checked("study")
KINDS["folder"] = (lambda v: Path(v) if isinstance(v, (str, Path)) else None, "a folder")
KINDS["wants"] = (lambda v: v if isinstance(v, (list, tuple)) and v and all(isinstance(w, dict) for w in v) else None, "a list of measures, each with its fields")


def guarded(study):
    """The shape of every study: run, and turn a fault into a result with status failed."""
    def outer(function):
        def run(model, *args, **options):
            try:
                return function(model, *args, **options)
            except CircuitError as exc:
                return failed(model, study, exc)
            except FileExistsError as exc:
                return failed(model, study, CircuitError("RESULT_EXISTS", f"{exc.filename} already holds a run; choose another folder or name", "study", "folder", "study"))
        run.__name__, run.__doc__ = function.__name__, function.__doc__
        return run
    return outer


def curves(axis, unit, x, columns):
    """The form of all results over something else than time."""
    return {"axis": {"label": axis, "unit": unit, "values": [float(v) for v in x]}, "curves": columns}


def runner(b, solver, emit, progress, start):
    """The time stepping that a circuit needs: the plain one, or the one that knows events."""
    if b.mixed:
        return Mixed(b.system, solver, emit, progress, given_start=start == "given", may_begin_given=start == "auto")
    return Transient(b.system, solver, emit, progress, given_start=start == "given")


def _points(values, what="values"):
    values = [float(v) for v in np.ravel(values)]
    if not values or len(values) > LIMIT or not all(map(math.isfinite, values)):
        raise CircuitError("SWEEP_VALUES", f"Expected 1 to {LIMIT} finite {what}", "study", what, "study")
    return values


@guarded("operating_point")
@takes(temperature="number")
def operating_point(model, *, temperature=27.0):
    b = Bench(model, temperature)
    z, used, how = b.rest()
    t = b.begin
    now = Now(b.system, z, None, t, False)
    readings = {}
    for part in b.system.parts:
        if hasattr(part, "readings"):
            readings[short(part.path)] = part.readings(now.of(part))
    values = {"points": [{"label": p.label, "source": p.source, "value": v, "unit": p.unit} for p, v in zip(b.probes, b.read(z, None, t, False), strict=True)], "devices": readings, "temperature_c": temperature}
    return record_result(model, "operating_point", "complete", b.remarks(z, None, t, False), ir=b.ir, values=values, solver={"method": "Newton", "way": how},
                         working=[*b.explain(z, None, t, after=False), b.balance(z, used, t)], fidelity=b.fidelity)


@guarded("dc_sweep")
@takes(target="text", values="reals", temperature="number")
def dc_sweep(model, target, values, *, temperature=27.0):
    """Points of rest while one value changes: a field such as V1.dc, a named parameter, or temperature."""
    values = _points(values)
    rows, b, z, used, noted = [], None, None, None, []
    fast = None
    for k, value in enumerate(values):
        if target == "temperature":
            b = Bench(model, value)
        elif fast is None:
            b = Bench(model, temperature, [(target, value)])
            name, _, field = target.rpartition(".")
            source = next((p for p in b.system.parts if short(p.path) == name and isinstance(p, Source)), None)
            fast = (source, field) if source and field == "dc" and source.p["shape"] == "constant" else False
        elif fast:
            fast[0].p[fast[1]] = value
        else:
            b = Bench(model, temperature, [(target, value)])
        if z is not None and len(z) != b.system.size + 1:
            z = used = None
        try:
            z, used, _ = b.rest(z, used, check=k == 0 or not fast)
        except CircuitError as exc:
            if exc.code != "NO_OPERATING_POINT":
                raise
            noted.append({"code": exc.code, "message": f"{target} = {value:g}: {exc.message}", "severity": "warning", "element_ref": None})
            rows.append([math.nan] * len(b.probes))
            z = used = None
            continue
        rows.append(b.read(z, after=False))
    if len(noted) == len(values):
        return record_result(model, "dc_sweep", "failed", [{**noted[0], "severity": "error"}], ir=b.ir)
    table = np.array(rows)
    columns = [{"label": p.label, "unit": p.unit, "values": [None if v != v else v for v in table[:, j].tolist()]} for j, p in enumerate(b.probes)]
    return record_result(model, "dc_sweep", "partial" if noted else "complete", noted, ir=b.ir, values=curves(target, "degC" if target == "temperature" else "SI", values, columns),
                         solver={"method": "Newton", "points": len(values)}, working=b.explain(z, after=False, title=f"{target} = {show(values[-1])}") if z is not None else [], fidelity=b.fidelity)


def frequencies(start, stop, per_decade=20):
    """From start to stop in Hz with an equal number of points per decade; both ends are hit."""
    if not (0 < start < stop) or per_decade < 1:
        raise CircuitError("SWEEP_VALUES", "Frequencies need 0 < start < stop and at least one point per decade", "study", "frequencies", "study")
    return np.geomspace(start, stop, max(int(math.ceil(per_decade * math.log10(stop / start))), 1) + 1).tolist()


def _solve_small(b, g, c, slopes, w, drive):
    lu = factor(b.system, g + 1j * w * c)
    return SmallNow(b.system, lu.solve(-drive), w, slopes), lu


def _drive(system, only=None):
    s = np.zeros(system.size + 1, dtype=complex)
    for row, sign, part in system.sources:
        s[row] += sign * (part.phasor() if only is None else float(part is only))
    return s[: system.size]


def response(b):
    """(answer, z, how) around the point of rest: answer(f) gives a table of complex readings, one row for each frequency in Hz."""
    drive = _drive(b.system)
    z, used, how = b.rest()
    g, c, slopes = b.small(z, used)

    def answer(f):
        rows = []
        for hz in f:
            now, _ = _solve_small(b, g, c, slopes, 2 * math.pi * hz, drive)
            rows.append([p(now) for p in b.probes])
        return np.array(rows, dtype=complex)
    return answer, z, how


SMALL = "small signals: the curves of the parts are replaced by their slopes at rest"


@guarded("ac")
@takes(frequencies_hz="reals", temperature="number")
def ac(model, frequencies_hz, *, temperature=27.0):
    """Amplitudes and phases for sources with `ac` set, in the linear circuit around the point of rest."""
    f = _points(frequencies_hz, "frequencies")
    b = Bench(model, temperature)
    if not _drive(b.system).any():
        raise CircuitError("NO_DRIVE", "No source has an ac value, so every answer would be 0. Set ac = 1 on the input.", b.ir["model_id"], "ac", "model")
    dropped = [p.label for p in b.probes if p.unit == "W"]
    b.probes = [p for p in b.probes if p.unit != "W"]
    message = f"{', '.join(dropped)}: power is a product and has no single amplitude at one frequency. Record v and i instead"
    if not b.probes:
        raise CircuitError("NO_READING", message, b.ir["model_id"], "record", "model")
    notes = [{"code": "NO_READING", "message": message, "severity": "warning", "element_ref": None}] if dropped else []
    answer, z, how = response(b)
    table = answer(f)
    columns = []
    for j, p in enumerate(b.probes):
        with np.errstate(divide="ignore"):
            size = 20 * np.log10(np.abs(table[:, j]))
        columns.append({"label": p.label, "unit": p.unit, "real": table[:, j].real.tolist(), "imaginary": table[:, j].imag.tolist(),
                        "decibel": [v if math.isfinite(v) else None for v in size.tolist()], "phase_deg": np.degrees(np.unwrap(np.angle(table[:, j]))).tolist()})
    first = {"title": f"f = {show(f[0])} Hz", "equation": "(G + j w C) z = -s", "substituted": f"w = 2 pi f = {show(2 * math.pi * f[0])} rad/s, {b.system.size} unknowns",
             "result": ", ".join(f"{p.label} = {abs(v):.6g} at {math.degrees(np.angle(v)):.4g} deg" for p, v in list(zip(b.probes, table[0], strict=True))[:6])}
    return record_result(model, "ac", "complete", notes, ir=b.ir, values=curves("frequency", "Hz", f, columns), solver={"method": "complex linear equations", "way": how, "points": len(f)},
                         working=[*b.explain(z, after=False), first], fidelity=[*b.fidelity, *([] if b.system.linear else [SMALL])])


@guarded("noise")
@takes(output="text", source="text", frequencies_hz="reals", temperature="number")
def noise(model, output, source, frequencies_hz, *, temperature=27.0):
    """Noise of resistors and junctions at `output`, a node or 'a, b', and referred to the input `source`.

    Every random current is independent, so powers add: S_out = sum |Z_k|^2 S_k. Z_k, the way from part k to the output, is found for
    all parts at once by solving the transposed equations.
    """
    f = _points(frequencies_hz, "frequencies")
    if any(b <= a for a, b in zip(f, f[1:], strict=False)):
        raise CircuitError("SWEEP_VALUES", "The frequencies of a noise study must rise, because the noise is added up between them", "study", "frequencies", "study")
    b = Bench(model, temperature)
    s, n = b.system, b.system.size
    ends = []
    for name in output.split(","):
        full = name.strip()
        k = s.node.get(full, s.node.get(f"{b.ir['parts'][0]['path'].split('/')[0]}/{full}"))
        if k is None:
            raise CircuitError("MISSING_LINK", f"There is no node {full!r}; there are: {', '.join(short(x) for x in list(s.node)[:20])}", full, "output", "study")
        ends.append(k)
    pick = np.zeros(n + 1)
    pick[ends[0]] += 1
    if len(ends) > 1:
        pick[ends[1]] -= 1
    feed = next((p for p in s.parts if isinstance(p, Source) and short(p.path) == source), None)
    if feed is None:
        raise CircuitError("MISSING_LINK", f"There is no source {source!r}", source, "source", "study")
    z, used, how = b.rest()
    g, c, slopes = b.small(z, used)
    now, silent, sources = Now(s, z, None, b.begin, False), set(), []
    for part in s.parts:
        if hasattr(part, "noise"):
            for p, m, density, _, kind in part.noise(now.of(part)):
                index = s.index[part.path]
                sources.append((f"{short(part.path)}, {kind}", index[p], index[m], density))
        elif part.type in ("opamp", "ideal_opamp"):
            silent.add(short(part.path))
    total, inputs, shares = [], [], np.zeros((len(f), len(sources)))
    drive = _drive(s, feed)
    for j, hz in enumerate(f):
        lu = factor(s, g + 2j * math.pi * hz * c)
        way = np.append(lu.solve_transposed(pick[:n].astype(complex)), 0.0)
        for k, (_, p, m, density) in enumerate(sources):
            shares[j, k] = abs(way[p] - way[m]) ** 2 * density
        gain = abs(way[:n] @ drive)
        total.append(shares[j].sum())
        inputs.append(total[-1] / gain**2 if gain > 0 else None)
    unit = "A" if feed.type == "current_source" else "V"
    columns = [{"label": "output", "unit": "V/sqrt(Hz)", "values": np.sqrt(total).tolist()},
               {"label": f"referred to {source}", "unit": f"{unit}/sqrt(Hz)", "values": [None if v is None else math.sqrt(v) for v in inputs]}]
    values = curves("frequency", "Hz", f, columns)
    if len(f) > 1:
        values["output_rms_v"] = math.sqrt(area(f, total))
        parts = {}
        for k, (name, *_) in enumerate(sources):
            parts[name] = area(f, shares[:, k])
        whole = sum(parts.values()) or 1.0
        values["shares"] = [{"part": name, "rms_v": math.sqrt(v), "share": v / whole} for name, v in sorted(parts.items(), key=lambda x: -x[1])]
    notes = [{"code": "SILENT_PART", "message": f"{', '.join(sorted(silent))}: this model of an amplifier has no noise of its own", "severity": "warning", "element_ref": None}] if silent else []
    working = [{"title": f"f = {show(f[0])} Hz", "element": name, "equation": "share = |Z|^2 S", "substituted": f"S = {show(density)} A^2/Hz", "result": f"{show(shares[0, k])} V^2/Hz"}
               for k, (name, _, _, density) in enumerate(sources)]
    return record_result(model, "noise", "complete", notes, ir=b.ir, values=values, solver={"method": "transposed complex equations", "way": how, "points": len(f)}, working=working,
                         fidelity=[*b.fidelity, "noise: thermal and shot noise only, no flicker noise at low frequency"])


def area(x, y):
    """Integral of y over x where y runs as a power of x between two points, the straight line on two logarithmic axes."""
    total = 0.0
    for x0, x1, y0, y1 in zip(x, x[1:], y, y[1:], strict=False):
        if y0 <= 0 or y1 <= 0 or x0 <= 0:
            total += (y0 + y1) / 2 * (x1 - x0)
            continue
        ratio, p = math.log(x1 / x0), math.log(y1 / y0) / math.log(x1 / x0)
        total += y0 * x0 * (math.expm1((p + 1) * ratio) / (p + 1) if abs(p + 1) > 1e-9 else ratio)
    return total


@guarded("transient")
@takes(folder="folder", temperature="number", start="text", name="text")
def transient(model, folder, *, temperature=27.0, start="auto", progress=None, name="waveforms"):
    """Over time, from the point of rest or, with start='given', from the initial values of capacitors and coils.

    'auto' is rest, and given values for a circuit that has no rest because its switches never stop. The result says which it was.
    """
    if start not in ("auto", "rest", "given"):
        raise CircuitError("START", "start is 'auto', 'rest' or 'given'", "study", "start", "study")
    b = Bench(model, temperature, mixed=True)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    writer = WaveformWriter(folder / name, [{"label": p.label, "source": p.source, "unit": p.unit} for p in b.probes])
    last, status, notes, working, run, values = {}, "failed", [], [], None, None

    def emit(t, z, rate, after=False):
        row = b.read(z, rate, t, after)
        if not all(map(math.isfinite, row)):
            raise CircuitError("NOT_FINITE", f"{b.probes[[math.isfinite(v) for v in row].index(False)].label} is no longer a finite number at t = {t:.9g} s", b.ir["model_id"], "record", "model")
        writer.append(t, row)
        last.update(t=t, z=z, rate=rate)
    try:
        run = runner(b, b.ir["solver"], emit, progress, start)
        status = run.run()
        if status == "partial":
            notes.append({"code": "RUN_STOPPED", "message": f"The run stopped at t = {run.t:.9g} s of {run.stop:.9g} s", "severity": "warning", "element_ref": None})
        if "because" in (getattr(run, "how", None) or ""):
            notes.append({"code": "GIVEN_START", "message": "The switches never come to rest, so the run began from the initial values of the parts, 0 where none is given", "severity": "info", "element_ref": None})
        elif getattr(run, "unsettled", None):
            names = ", ".join(sorted({short(k).rpartition(".")[0] for k in run.unsettled})[:8])
            notes.append({"code": "STATE_WITHOUT_REST", "message": f"The run began at rest, but these signals have no rest of their own and began from their initial value: {names}", "severity": "info", "element_ref": None})
        working = b.explain(last["z"], last["rate"], last["t"], f"t = {show(last['t'], 9)} s", False)
        if b.system.logic:
            from qe_circuit.digital import study as digital
            b.system.logic.finish(int(run.t / digital.PS))
            logic, found = digital.summary(b.system.logic)
            values = {"logic": logic}
            notes += found
            working += digital.explain(b.system.logic)
        notes += b.remarks(last["z"], last["rate"], last["t"], False)
    except CircuitError as exc:
        notes.append(exc.diagnostic())
        status = "failed"
    finally:
        writer.close(status)
    solver = {} if run is None else {"steps": run.steps, "rejected_steps": run.rejected, "newton_turns": run.turns, "new_starts": run.restarts, "relative_tolerance": run.rtol,
                                     "absolute_tolerance": run.atol, "way": getattr(run, "how", None), "step_s": run.fixed}
    if b.mixed and run is not None:
        solver |= {"events": run.events, "switchings": len(run.changes)}
    return record_result(model, "transient", status, notes, ir=b.ir, working=working, values=values, solver=solver, reached=last.get("t"), waveforms=name, fidelity=b.fidelity)


def run_rows(b, solver=None, start="rest", progress=None):
    """(t, readings) of a run as arrays, for studies that need the numbers and not a file."""
    rows = []

    def emit(t, z, rate, after=False):
        rows.append([t, *b.read(z, rate, t, after)])
        if len(rows) * len(rows[0]) > 50_000_000:
            raise CircuitError("MEMORY_LIMIT", "The run has too many rows to keep; read fewer signals or use a longer step", b.ir["model_id"], "record", "model")
    run = runner(b, solver or b.ir["solver"], emit, progress, start)
    run.run()
    b.run = run
    data = np.array(rows)
    return data[:, 0], data[:, 1:]


def harmonics(t, y, frequency, count, stop):
    """Complex amplitudes of n f over whole periods up to `stop`, exact for a curve of straight lines between the rows."""
    begin, near = stop - 1 / frequency, 1e-9 / frequency
    # At a jump two rows share one time: the period begins with the later row and ends with the earlier one.
    a, b = int(np.searchsorted(t, begin + near, side="right")), int(np.searchsorted(t, stop - near, side="left"))
    left = y[a - 1] if a and t[a - 1] > begin - near else np.interp(begin, t, y)
    right = y[b] if b < len(t) and t[b] < stop + near else np.interp(stop, t, y)
    tt, yy = np.concatenate([[begin], t[a:b], [stop]]) - begin, np.concatenate([[left], y[a:b], [right]])
    solid = np.diff(tt) > 0
    h, y0, y1 = np.diff(tt)[solid], yy[:-1][solid], yy[1:][solid]
    out = [complex(np.sum((y1 + y0) / 2 * h) * frequency)]
    for n in range(1, count + 1):
        w = 2 * math.pi * n * frequency
        e0, e1 = np.exp(-1j * w * tt[:-1][solid]), np.exp(-1j * w * tt[1:][solid])
        part = (y1 * e1 - y0 * e0) / (-1j * w) + (y1 - y0) / h * (e1 - e0) / w**2
        out.append(complex(2 * frequency * part.sum()))
    return out


@guarded("fourier")
@takes(frequency="number", signal="text", count="whole", temperature="number", start="text")
def fourier(model, frequency, *, signal=None, count=9, temperature=27.0, start="rest"):
    """Harmonics of the last period of a run, and the total harmonic distortion."""
    if not frequency > 0 or not 1 <= count <= 1000:
        raise CircuitError("SWEEP_VALUES", "Expected a frequency above 0 and 1 to 1000 harmonics", "study", "frequency", "study")
    b = Bench(model, temperature)
    solver = dict(b.ir["solver"])
    if solver["stop_s"] - solver.get("start_s", 0.0) < 2 / frequency:
        raise CircuitError("SHORT_RUN", "The run must hold at least two periods, so that the last two can be compared", b.ir["model_id"], "stop_s", "solver")
    points = max(400, 20 * count)
    for limit in ("max_step_s", *(("step_s",) if "step_s" in solver else ())):          # a fixed step of the model gives way as well: too few points would read a sine as nothing
        solver[limit] = min(solver.get(limit, math.inf), 1 / (points * frequency))
    names = [p.label for p in b.probes]
    if signal is not None and signal not in names:
        raise CircuitError("MISSING_LINK", f"There is no signal {signal!r}; there are: {', '.join(names)}", "study", "signal", "study")
    chosen = names if signal is None else [signal]
    t, y = run_rows(b, solver, start)
    out, notes = [], []
    for name in chosen:
        k = names.index(name)
        now, before = harmonics(t, y[:, k], frequency, count, t[-1]), harmonics(t, y[:, k], frequency, count, t[-1] - 1 / frequency)
        size = [abs(v) for v in now]
        base = size[1]
        moved = max(abs(a - c) for a, c in zip(now, before, strict=True))
        if moved > 1e-3 * max(size) and max(size) > 1e-9:
            notes.append({"code": "NOT_SETTLED", "message": f"{name}: the last two periods still differ by {moved:.2g}; run longer", "severity": "warning", "element_ref": None})
        thd = math.sqrt(sum(v * v for v in size[2:])) / base if base > 0 else None
        out.append({"label": name, "unit": b.probes[k].unit, "mean": now[0].real, "amplitudes": size[1:], "phases_deg": [math.degrees(math.atan2(v.real, -v.imag)) for v in now[1:]], "thd": thd})
    working = [{"title": o["label"], "equation": "THD = sqrt(A2^2 + A3^2 + ...) / A1", "substituted": f"A1 = {show(o['amplitudes'][0])}, others {show(o['amplitudes'][1:6])}",
                "result": "no fundamental" if o["thd"] is None else f"THD = {100 * o['thd']:.4g} %"} for o in out]
    return record_result(model, "fourier", "partial" if notes else "complete", notes, ir=b.ir, values={"frequency_hz": frequency, "signals": out}, solver={"method": solver["method"], "points_per_period": points},
                         working=working, fidelity=b.fidelity)


# ---- many runs -----------------------------------------------------------------------------------------------------------------------------------

READERS = {"last": lambda t, y: y[-1], "max": lambda t, y: y.max(), "min": lambda t, y: y.min(), "peak_to_peak": lambda t, y: y.max() - y.min(),
           "mean": lambda t, y: np.trapezoid(y, t) / (t[-1] - t[0]), "rms": lambda t, y: math.sqrt(np.trapezoid(y * y, t) / (t[-1] - t[0]))}


def reading(b, want, trace=None, title=""):
    """One number of a circuit. `want` is {"signal": label, "study": "rest" | "transient" | "ac", "take": ..., "frequency": ...}.

    With a list as `trace`, the calculation behind the number is added to it.
    """
    names = [p.label for p in b.probes]
    for field, good, text in (("signal", isinstance(want.get("signal"), str), "the name of a signal"), ("take", isinstance(want.get("take", ""), str), "a text"), ("study", isinstance(want.get("study", ""), str), "a text"),
                              ("label", want.get("label") is None or isinstance(want["label"], str), "a text"),
                              ("frequency", want.get("study") != "ac" or (number(want.get("frequency")) or 0) > 0, "a number above 0")):
        if not good:
            raise CircuitError("ARGUMENT", f"The field {field} of a measure must be {text}", "study", field, "study")
    if want["signal"] not in names:
        raise CircuitError("MISSING_LINK", f"There is no signal {want['signal']!r}; there are: {', '.join(names)}", "study", "signal", "study")
    k, study = names.index(want["signal"]), want.get("study", "rest")
    label = f"{title}: {_title(want)}" if title else _title(want)
    if study == "rest":
        z, used, _ = b.rest()
        value = b.read(z, after=False)[k]
        if trace is not None:
            trace += [*b.explain(z, title=label, after=False), {**b.balance(z, used, b.begin), "title": label}, {"title": label, "equation": f"reading = {want['signal']}", "substituted": "at rest", "result": show(value)}]
        return value
    if study == "ac":
        if b.probes[k].unit == "W":                # as in ac(): a product of two amplitudes is neither the mean power nor its amplitude
            path, _, port = b.probes[k].source.rpartition(".")
            raise CircuitError("NO_READING", f"{want['signal']}: power is a product and has no single amplitude at one frequency. Read v and i instead", path, port)
        z, used, _ = b.rest()
        now, _ = _solve_small(b, *b.small(z, used), 2 * math.pi * want["frequency"], _drive(b.system))
        value = complex(b.probes[k](now))
        if trace is not None:
            trace += [*b.explain(z, title=label, after=False), {"title": label, "equation": "(G + j w C) z = -s, reading = |z|", "substituted": f"w = 2 pi {show(float(want['frequency']))} rad/s, z = {show(value.real)} {'-' if value.imag < 0 else '+'} j {show(abs(value.imag))}", "result": show(abs(value))}]
        return abs(value)
    if study == "transient" and want.get("take", "last") in READERS:
        b.probes = [b.probes[k]]
        t, y = run_rows(b, start=want.get("start", "rest"))
        value = float(READERS[want.get("take", "last")](t, y[:, 0]))
        if trace is not None:
            trace += [{"title": label, "equation": "G z + dQ/dt + i(z) + s(t) = 0, step by step", "substituted": f"{len(t)} instants from {show(float(t[0]))} s to {show(float(t[-1]))} s", "result": f"{want['signal']} from {show(float(y.min()))} to {show(float(y.max()))}"},
                      {"title": label, "equation": f"reading = {want.get('take', 'last').replace('_', ' ')} of {want['signal']}", "substituted": f"{len(t)} values", "result": show(value)}]
        return value
    raise CircuitError("SWEEP_VALUES", f"Unknown reading; study is rest, ac or transient, take is one of {', '.join(READERS)}", "study", "take", "study")


@guarded("sweep")
@takes(target="text", values="reals", wants="wants", temperature="number")
def sweep(model, target, values, wants, *, temperature=27.0):
    """Readings for each value of a field, a parameter or the temperature."""
    values = _points(values)
    rows, working = [], []
    for k, value in enumerate(values):
        t, changes = (value, ()) if target == "temperature" else (temperature, [(target, value)])
        # The first and the last value show their calculation; all others run the same way.
        rows.append([reading(Bench(model, t, changes), w, working if k in (0, len(values) - 1) else None, f"{target} = {show(value)}") for w in wants])
    table = np.array(rows)
    columns = [{"label": _title(w), "unit": "SI", "values": table[:, j].tolist()} for j, w in enumerate(wants)]
    b = Bench(model, temperature)
    return record_result(model, "sweep", "complete", [], ir=b.ir, values=curves(target, "degC" if target == "temperature" else "SI", values, columns), working=working, solver={"method": "one run per value", "runs": len(values)}, fidelity=b.fidelity)


def _title(want):
    study = want.get("study", "rest")
    if want.get("label"):
        return want["label"]
    if study == "ac":
        return f"{want['signal']} at {want['frequency']:g} Hz"
    return want["signal"] + (" at rest" if study == "rest" else f", {want.get('take', 'last').replace('_', ' ')}")


def _intervals(limits, count):
    """[(low, high)] for each reading. An interval that nothing can lie in would give a share that means nothing."""
    pairs = [tuple(p) if isinstance(p, (list, tuple, np.ndarray)) else () for p in limits] if isinstance(limits, (list, tuple, np.ndarray)) else []
    try:
        pairs = [tuple(number(v) for v in p) for p in pairs]
    except OverflowError:                                         # a whole number beyond the range of a computer number
        pairs = []
    if len(pairs) != count or any(len(p) != 2 or None in p or p[0] >= p[1] for p in pairs):
        raise CircuitError("SWEEP_VALUES", f"Limits need one pair (low, high) of finite numbers with low below high for each reading; there {'is 1 reading' if count == 1 else f'are {count} readings'}", "study", "limits", "study")
    return pairs


@guarded("sweep")
@takes(wants="wants", runs="whole", seed="whole", distribution="text", temperature="number")
def tolerance(model, wants, *, runs=500, seed=1, distribution="uniform", temperature=27.0, limits=None):
    """Random values within the `tolerance` of every resistor, capacitor and coil, and the corners as a bound.

    uniform: every value within the tolerance is equally likely. normal: the tolerance is three standard deviations, cut there.
    The same seed gives the same runs. `limits` is a list of (low, high) per reading, for the share of circuits that pass.
    """
    for field, good, text in (("runs", 1 <= runs <= LIMIT, f"a number from 1 to {LIMIT}"), ("seed", 0 <= seed < 2**53, "a whole number from 0 to 2^53 - 1"), ("distribution", distribution in ("uniform", "normal"), "uniform or normal")):
        if not good:
            raise CircuitError("SWEEP_VALUES", f"The field {field} of a tolerance study must be {text}", "study", field, "study")
    limits = None if limits is None else _intervals(limits, len(wants))
    base = Bench(model, temperature)
    fields = {"resistor": "resistance", "capacitor": "capacitance", "inductor": "inductance"}
    loose = [(short(p.path), fields[p.type], p.p[fields[p.type]], p.p["tolerance"]) for p in base.system.parts if p.type in fields and p.p["tolerance"] > 0]
    if not loose:
        raise CircuitError("NO_TOLERANCE", "No part has a tolerance above 0", base.ir["model_id"], "tolerance", "model")
    working = []
    nominal = [reading(Bench(model, temperature), w, working, "nominal values") for w in wants]
    random = np.random.Generator(np.random.PCG64(seed))
    rows = []
    for _ in range(runs):
        u = random.uniform(-1, 1, len(loose)) if distribution == "uniform" else np.clip(random.normal(0, 1 / 3, len(loose)), -1, 1)
        changes = [(f"{name}.{field}", value * (1 + tol * x)) for (name, field, value, tol), x in zip(loose, u, strict=True)]
        rows.append([reading(Bench(model, temperature, changes), w) for w in wants])
    table = np.array(rows)
    out = []
    for j, w in enumerate(wants):
        # Each part alone, up and down: the signs give the two corners that are worst when the effect of a part keeps its direction.
        effect = []
        for name, field, value, tol in loose:
            up, down = (reading(Bench(model, temperature, [(f"{name}.{field}", value * (1 + s * tol))]), w) for s in (1, -1))
            effect.append((name, (up - down) / 2))
        corner = []
        for side in (1, -1):
            changes = [(f"{name}.{field}", value * (1 + side * math.copysign(tol, e))) for (name, field, value, tol), (_, e) in zip(loose, effect, strict=True)]
            corner.append(reading(Bench(model, temperature, changes), w))
        y = table[:, j]
        entry = {"label": _title(w), "nominal": nominal[j], "mean": float(y.mean()), "standard_deviation": float(y.std(ddof=1)) if runs > 1 else None, "min": float(y.min()), "max": float(y.max()),
                 "quantiles": {str(q): float(np.quantile(y, q)) for q in (0.01, 0.05, 0.5, 0.95, 0.99)}, "corner_low": min(corner), "corner_high": max(corner),
                 "effects": [{"part": n, "half_width": abs(e)} for n, e in sorted(effect, key=lambda x: -abs(x[1]))], "values": y.tolist()}
        if limits:
            low, high = limits[j]
            entry["yield"] = float(np.mean((y >= low) & (y <= high)))
        out.append(entry)
        title = f"statistics: {_title(w)}"
        lines = [("mean = sum(y) / n", f"sum {show(float(y.sum()))}, n = {runs}", show(entry["mean"]))]
        if runs > 1:
            lines.append(("s = sqrt(sum((y - mean)^2) / (n - 1))", f"sum of squares {show(float(((y - y.mean()) ** 2).sum()))}, n - 1 = {runs - 1}", show(entry["standard_deviation"])))
        lines += [(f"effect of {n} = (y(+tolerance) - y(-tolerance)) / 2", f"all others at their nominal value {show(nominal[j])}", show(float(e))) for n, e in effect]
        lines += [(f"corner {'high' if side > 0 else 'low'}: every part at the end that moves the reading {'up' if side > 0 else 'down'}",
                   ", ".join(f"{name} {'+' if side * math.copysign(1, e) > 0 else '-'}{100 * tol:g} %" for (name, _, _, tol), (_, e) in zip(loose, effect, strict=True)), show(float(c))) for side, c in zip((1, -1), corner, strict=True)]
        if limits:
            lines.append((f"yield = share of runs with {show(float(low))} <= y <= {show(float(high))}", f"{int(((y >= low) & (y <= high)).sum())} of {runs}", show(entry["yield"])))
        working += [{"title": title, "equation": a, "substituted": b_, "result": c} for a, b_, c in lines]
    return record_result(model, "sweep", "complete", [], ir=base.ir, working=working, values={"readings": out, "seed": seed, "distribution": distribution}, solver={"method": "random values", "runs": runs},
                         fidelity=[*base.fidelity, "tolerance study: parts vary independently of each other"])
