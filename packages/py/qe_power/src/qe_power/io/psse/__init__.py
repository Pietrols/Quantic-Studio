"""PSS/E raw data (.raw), revision 33, to network v1.

Field names and units: the PowerFlowData.jl and PowSyBl documentation, the grg-pssedata reader (BSD licence) and the MATPOWER
converter (BSD licence); docs/sources/entries lists them. Other revisions have other columns and are refused.
"""
import cmath
import math

from qe_power.io.build import Builder, ImportProblem

from .records import sections

VOLTAGE = 1  # COD: the winding controls a voltage
WHOLE = 1e-6
LEFT_OUT = {
    "TWO-TERMINAL DC": ("Two-terminal DC lines. Their power is missing at both ends", 3), "VOLTAGE SOURCE CONVERTER": ("DC lines with voltage source converters. Their power is missing at both ends", 3),
    "MULTI-TERMINAL DC": ("Lines of multi-terminal DC data. Their power is missing", 1), "FACTS": ("FACTS devices", 1), "GNE": ("Lines of user-defined devices (GNE)", 1),
    "INDUCTION MACHINE": ("Induction machines. Their power is missing", 1), "MULTI-SECTION LINE": ("Groupings of line sections. The sections themselves are imported", 1),
    "INTER-AREA TRANSFER": ("Transfers between areas", 1),
}


def read_psse(text, name, frequency_hz=50):
    head, found = sections(text)
    revision = int(head.number(2, 0))
    if revision != 33:
        raise ImportProblem(f"revision {revision or 'unknown'} of the raw data is not supported. Save the case as version 33 in PSS/E")
    if int(head.number(0, 0)) != 0:
        raise ImportProblem("the file changes another case (IC = 1), so it is not complete on its own")
    stated = head.number(5, 0)
    frequency = int(stated) if stated in (50, 60) else frequency_hz
    build = Builder(name, head.number(1, 100), frequency)
    if stated not in (50, 60):
        build.note("ASSUMED", f"The file gives no frequency of 50 or 60 Hz; {frequency} Hz is used")
    kinds = {}
    for r in found["BUS"]:
        number = r.whole(0)
        kinds[number] = r.whole(3, 1)
        build.terminal(number, r.text(1), r.number(2, 0), r.number(7, 1), r.number(8, 0), r.number(10, 0.9), r.number(9, 1.1), kinds[number] == 4)
    _loads(build, found["LOAD"])
    for r in found["FIXED SHUNT"]:
        build.shunt(f"shunt-{r.whole(0)}-{r.text(1, '1')}", r.whole(0), r.number(3, 0), r.number(4, 0), r.whole(2, 1) == 0)
    _generators(build, found["GENERATOR"], kinds)
    for r in found["BRANCH"]:
        _line(build, r)
    for rows in _transformers(found["TRANSFORMER"]):
        (_two if len(rows) == 4 else _three)(build, *rows)
    for r in found["SWITCHED SHUNT"]:
        _bank(build, r)
    for title, (text_, lines) in LEFT_OUT.items():
        if found.get(title):
            build.note("NOT_IMPORTED", f"{text_} ({math.ceil(len(found[title]) / lines)})")
    return build.finish()


def _loads(build, rows):
    """Constant power, current and admittance are three loads, which together draw what the file says."""
    for r in rows:
        number, circuit, off = r.whole(0), r.text(1, "1"), r.whole(2, 1) == 0
        # The reactive power of a constant admittance is negative for an inductive load; network v1 counts consumption.
        for part, model, p, q in (("", "constant_power", r.number(5, 0), r.number(6, 0)), ("-current", "constant_current", r.number(7, 0), r.number(8, 0)), ("-impedance", "constant_impedance", r.number(9, 0), -r.number(10, 0))):
            build.load(f"load-{number}-{circuit}{part}", number, model, p, q, off)


def _generators(build, rows, kinds):
    plants = {}
    for r in rows:
        number, remote, wind = r.whole(0), r.whole(7, 0), r.whole(26, 0)
        name = f"generator-{number}-{r.text(1, '1')}"
        row = {"name": name, "p": r.number(2, 0), "q": r.number(3, 0), "high": r.number(4, 9999), "low": r.number(5, -9999), "v": r.number(6, 1), "sn": r.number(8, build.base),
               "off": r.whole(14, 1) != 1, "p_high": r.number(16, 9999), "p_low": r.number(17, -9999), "remote": remote if remote not in (0, number) else None}
        if r.number(11, 0) or r.number(12, 0):
            build.note("NOT_IMPORTED", "The step-up transformer inside the generator data. The load flow does not use it", name)
        if wind in (2, 3):
            row |= {"low": row["q"], "high": row["q"]}
            build.note("SIMPLIFIED", "A wind machine with limits from its power factor keeps the reactive power of the file", name)
        plants.setdefault(number, []).append(row)
    for number, machines in plants.items():
        kind = {2: "voltage", 3: "slack"}.get(kinds.get(number), "pq")
        if kind == "slack":
            for m in machines:
                m["remote"] = None
        build.machines(number, kind, machines)


def _line(build, r):
    i, j = r.whole(0), abs(r.whole(1))  # a minus sign marks the metered end
    circuit, off = r.text(2, "1"), r.whole(13, 1) == 0
    name = f"line-{i}-{j}-{circuit}"
    if circuit.startswith(("@", "*")):  # breakers and switches of revisions up to 33
        build.add("switches", f"switch-{i}-{j}-{circuit[1:] or '1'}", **{"from": build.at(i, name), "to": build.at(j, name)}, kind="circuit_breaker" if circuit[0] == "@" else "disconnector", closed=not off)
        return
    build.branch(name, i, j, complex(r.number(3, 0), r.number(4, 0)), r.number(5, 0), 1.0, 0.0, r.number(6, 0), off)
    for end, bus, k in (("i", i, 9), ("j", j, 11)):
        build.shunt(f"{name}-shunt-{end}", bus, r.number(k, 0) * build.base, r.number(k + 1, 0) * build.base, off)


def _transformers(rows):
    k = 0
    while k < len(rows):
        size = 4 if rows[k].whole(2, 0) == 0 else 5
        if k + size > len(rows):
            raise ImportProblem(f"line {rows[k].line}: this transformer needs {size} lines")
        yield rows[k:k + size]
        k += size


class _Winding:
    """One winding line. ratio is per unit of the base voltage of its bus, and so are the tap limits."""

    def __init__(self, build, r, bus, code, name):
        kv = build.kv.get(bus)
        if kv is None:
            raise ImportProblem(f"{name} is connected to bus {bus}, which is not in the bus data")
        self.bus, self.row, self.kv, self.nominal = bus, r, kv, r.number(1, 0) or kv
        unit = {1: 1.0, 2: 1 / kv, 3: self.nominal / kv}.get(code)
        if unit is None:
            raise ImportProblem(f"line {r.line}: the winding code CW = {code} is not known")
        self.ratio, self.angle = r.number(0, kv if code == 2 else 1) * unit, r.number(2, 0)
        if not self.ratio > 0:
            raise ImportProblem(f"line {r.line}: the winding voltage must be positive")
        self.rate, self.control, self.controlled = r.number(3, 0), r.whole(6, 0), abs(r.whole(7, 0))
        self.high, self.low, self.v_high, self.v_low, self.positions = r.number(8, 1.1) * unit, r.number(9, 0.9) * unit, r.number(10, 1.1), r.number(11, 0.9), r.whole(12, 33)
        if r.whole(13, 0):
            build.note("NOT_IMPORTED", "The impedance does not change with the tap (correction tables)", name)
        if abs(self.control) not in (0, VOLTAGE):
            build.note("NOT_IMPORTED", "Control of power by the transformer. Its position stays as in the file", name)

    def changer(self, build, name):
        """The present position is number 0, so the ratio of the file is met exactly wherever it lies between two steps."""
        if abs(self.control) != VOLTAGE or self.positions < 2 or not self.high > self.low:
            return None
        step = (self.high - self.low) / (self.positions - 1)
        fields = {"tap_step_percent": 100 * step / self.ratio, "tap_neutral": 0, "tap_position": 0,
                  "tap_min": min(0, math.ceil((self.low - self.ratio) / step - WHOLE)), "tap_max": max(0, math.floor((self.high - self.ratio) / step + WHOLE))}
        if self.controlled and self.v_low < self.v_high:
            fields["tap_controller"] = {"enabled": self.control > 0, "controlled_terminal": build.at(self.controlled, name)["terminal"], "v_setpoint_pu": (self.v_low + self.v_high) / 2, "lower_pu": self.v_low, "upper_pu": self.v_high, "mode": "stepped"}
        elif self.control > 0:
            build.note("NOT_IMPORTED", "Voltage control without a bus or a band", name)
        return fields


def _impedance(build, code, r, x, mva, winding, name, line):
    """Per unit on the system base and the bus voltages."""
    mva = mva or build.base
    if code == 1:
        return complex(r, x)
    if code not in (2, 3):
        raise ImportProblem(f"line {line}: the impedance code CZ = {code} is not known")
    if code == 3:  # load loss in watt and size of the impedance
        r = r / 1e6 / mva
        if abs(x) < r:
            raise ImportProblem(f"line {line}: {name} loses more than its impedance allows")
        x = math.copysign(math.sqrt(x * x - r * r), x)
    if abs(winding.nominal / winding.kv - 1) > 1e-3:
        build.note("ASSUMED", "The impedance is taken on the base voltage of the bus, although the winding has another nominal voltage. Descriptions of the format differ here", name)
    return complex(r, x) * build.base / mva


def _magnetising(build, head, mva, winding, name, off):
    """At the bus of winding 1."""
    code, a, b = head.whole(6, 1), head.number(7, 0), head.number(8, 0)
    if not (a or b):
        return
    if code == 2:  # no-load loss in watt and current per unit on the winding base
        square = (winding.kv / winding.nominal) ** 2
        g = a / 1e6 / build.base * square
        y = b * (mva or build.base) / build.base * square
        if y < g:
            raise ImportProblem(f"line {head.line}: {name} has more no-load loss than its magnetising current allows")
        a, b = g, -math.sqrt(y * y - g * g)
    build.shunt(f"{name}-magnetising", winding.bus, a * build.base, b * build.base, off)


def _two(build, head, data, first, second):
    i, j, circuit = head.whole(0), abs(head.whole(1)), head.text(3, "1")
    name, off, code = f"transformer-{i}-{j}-{circuit}", head.whole(11, 1) == 0, head.whole(4, 1)
    one = _Winding(build, first, i, code, name)
    kv = build.kv.get(j)
    if kv is None:
        raise ImportProblem(f"{name} is connected to bus {j}, which is not in the bus data")
    nominal = second.number(1, 0) or kv
    two = second.number(0, kv if code == 2 else 1) * {1: 1.0, 2: 1 / kv, 3: nominal / kv}[code]
    if not two > 0:
        raise ImportProblem(f"line {second.line}: the winding voltage must be positive")
    mva = data.number(2, build.base)
    z = _impedance(build, head.whole(5, 1), data.number(0, 0), data.number(1, 0), mva, one, name, data.line)
    # Two ideal ratios around z: moving that of winding 2 to the other side multiplies z by its square.
    build.branch(name, i, j, z * two ** 2, 0.0, one.ratio / two, one.angle, one.rate, off, transformer=True, changer=one.changer(build, name))
    if head.text(10):
        build.model["transformers_2w"][-1]["name"] = head.text(10)
    _magnetising(build, head, mva, one, name, off)


def _three(build, head, data, *lines):
    buses = [abs(head.whole(k)) for k in range(3)]
    name, status, code = "transformer-" + "-".join(map(str, buses)) + f"-{head.text(3, '1')}", head.whole(11, 1), head.whole(4, 1)
    w = [_Winding(build, r, bus, code, name) for r, bus in zip(lines, buses, strict=True)]
    # Pairs 1-2, 2-3 and 3-1 in the file.
    z12, z23, z31 = (_impedance(build, head.whole(5, 1), data.number(3 * k, 0), data.number(3 * k + 1, 0), data.number(3 * k + 2, build.base), w[k], name, data.line) for k in range(3))
    _magnetising(build, head, data.number(2, build.base), w[0], name, status in (0, 4))
    if status in (2, 3, 4):
        gone = {2: 1, 3: 2, 4: 0}[status]
        a, b = (k for k in range(3) if k != gone)
        pair = {frozenset((0, 1)): z12, frozenset((1, 2)): z23, frozenset((2, 0)): z31}[frozenset((a, b))]
        build.note("SIMPLIFIED", "One winding is out of service, so the other two became a two-winding transformer", name)
        build.branch(name, w[a].bus, w[b].bus, pair * w[b].ratio ** 2, 0.0, w[a].ratio / w[b].ratio, w[a].angle - w[b].angle, w[a].rate, False, transformer=True, changer=w[a].changer(build, name))
        return
    between = {frozenset((0, 1)): z12, frozenset((1, 2)): z23, frozenset((2, 0)): z31}
    order = sorted(range(3), key=lambda k: -w[k].kv)
    sides = dict(zip(("hv", "lv", "tv"), order, strict=True))
    if any(x.rate <= 0 for x in w):
        build.note("ASSUMED", f"No rating in the file, {build.base:g} MVA is used. Its loading means nothing until you enter the rated power", name)
    sn = {side: float(w[k].rate if w[k].rate > 0 else build.base) for side, k in sides.items()}
    fields = {f"sn_{s}_mva": sn[s] for s in sides} | {f"vn_{s}_kv": w[k].ratio * w[k].kv for s, k in sides.items()}
    for a, b in (("hv", "lv"), ("hv", "tv"), ("lv", "tv")):
        z = between[frozenset((sides[a], sides[b]))] * min(sn[a], sn[b]) / build.base
        fields |= {f"r_{a[0]}{b[0]}_pu": z.real, f"x_{a[0]}{b[0]}_pu": z.imag}
    hv = w[sides["hv"]]
    for side in ("lv", "tv"):
        turn = hv.angle - w[sides[side]].angle
        fields[f"phase_shift_{side}_degree"] = math.degrees(cmath.phase(cmath.rect(1, math.radians(turn))))
    changers = [(side, w[k].changer(build, name)) for side, k in sides.items()]
    changers = sorted((c for c in changers if c[1]), key=lambda c: not (c[1].get("tap_controller") or {}).get("enabled"))
    if changers:
        fields |= changers[0][1] | {"tap_side": changers[0][0]}
        if len(changers) > 1:
            build.note("SIMPLIFIED", "Several windings have a tap changer; only one can move here", name)
    build.add("transformers_3w", name, head.text(10) or None, status == 0, **{s: build.at(w[k].bus, name) for s, k in sides.items()}, model="direct", **fields)


def _bank(build, r):
    number, mode, off, now = r.whole(0), r.whole(1, 1), r.whole(3, 1) == 0, r.number(9, 0)
    name = build.fresh(f"switched-shunt-{number}")
    build.used.discard(name)
    blocks = []
    for k in range(10, 26, 2):
        steps, size = r.whole(k, 0), r.number(k + 1, 0)
        if not (steps and size):
            break
        blocks.append((steps, size))
    sizes = {size for _, size in blocks}
    on = now / blocks[0][1] if blocks else 0
    total = sum(steps for steps, _ in blocks)
    if len(sizes) != 1 or abs(on - round(on)) > 1e-3 or not 0 <= round(on) <= total:
        if mode and blocks:
            build.note("SIMPLIFIED", "A bank with steps of different size, or between two steps, stays at the value of the file", name)
        build.shunt(name, number, 0, now, off)
        return
    fields = {"steps_max": total, "steps_on": round(on)}
    low, high, where = r.number(5, 1), r.number(4, 1), r.whole(6, 0) or number
    if mode in (1, 2) and low < high:
        fields["shunt_controller"] = {"enabled": True, "controlled_terminal": build.at(where, name)["terminal"], "lower_pu": low, "upper_pu": high}
        if mode == 2:
            build.note("SIMPLIFIED", "A continuous bank switches in its steps", name)
    elif mode:
        build.note("NOT_IMPORTED", "Control of a bank by something other than a voltage band. Its steps stay as in the file", name)
    build.shunt(name, number, 0, blocks[0][1], off, **fields)


__all__ = ["read_psse"]
