"""The equations of a circuit, with the name of the part and node behind every row.

Unknowns z: node voltages without ground, nodes inside parts, then currents of branches. One extra row and column stand for ground
while the parts write their shares; the solver leaves them out.
"""
from __future__ import annotations

import math

import numpy as np

from qe_circuit.compile import build, make_part
from qe_circuit.errors import CircuitError

from . import devices, machines, parts, switches  # noqa: F401  (fill the catalogue)
from .parts import Part
from .solve import truly_singular

K, Q, ZERO_C = 1.380649e-23, 1.602176634e-19, 273.15      # exact values of the SI; J/K, C, K


class Stamps:
    """What a part may write. Names are its terminals, inner nodes and branches."""

    def __init__(self, system, part, index):
        self.system, self.part, self.index = system, part, index
        self.temperature = system.temperature

    def g(self, row, column, value):
        self.system.G[self.index[row], self.index[column]] += value

    def c(self, row, column, value):
        self.system.C[self.index[row], self.index[column]] += value

    def conductance(self, a, b, value):
        for r, k, s in ((a, a, 1), (b, b, 1), (a, b, -1), (b, a, -1)):
            self.g(r, k, s * value)

    def capacitance(self, a, b, value):
        for r, k, s in ((a, a, 1), (b, b, 1), (a, b, -1), (b, a, -1)):
            self.c(r, k, s * value)

    def transfer(self, p, n, cp, cn, value):
        for r, k, s in ((p, cp, 1), (p, cn, -1), (n, cp, -1), (n, cn, 1)):
            self.g(r, k, s * value)

    def branch(self, name, p, n):
        """The current `name` flows from p through the part to n; its row starts as v(p) - v(n) = 0."""
        self.inject(p, name, 1.0)
        self.inject(n, name, -1.0)
        self.row(name, p, 1.0)
        self.row(name, n, -1.0)

    def inject(self, node, current, share):
        self.g(node, current, share)

    def row(self, branch, name, factor):
        self.g(branch, name, factor)

    def constant(self, row, value):
        """A term without an unknown, such as the forward voltage of a diode. Only parts with modes have one."""
        raise NotImplementedError

    def flux(self, branch, current, inductance):
        self.c(branch, current, -inductance)

    def source(self, row, part, sign):
        self.system.sources.append((self.index[row], sign, part))


class _Alone(Stamps):
    """Notes the shares of one part instead of adding them to the circuit."""

    def __init__(self, system, part):
        super().__init__(system, part, system.index[part.path])
        self.shares, self.stored, self.given = [], [], []

    def g(self, row, column, value):
        self.shares.append((self.index[row], self.index[column], value))

    def c(self, row, column, value):
        self.stored.append((self.index[row], self.index[column], value))

    def source(self, row, part, sign):
        self.given.append((self.index[row], sign))

    def constant(self, row, value):
        self.given.append((self.index[row], value))


class System:
    def __init__(self, ir, temperature=27.0, gmin=1e-12, make=make_part):
        if temperature <= -ZERO_C:
            raise CircuitError("TEMPERATURE", "The temperature is not above absolute zero", ir["model_id"], "temperature", "model")
        self.temperature, self.gmin = float(temperature), gmin
        self.vt = K * (temperature + ZERO_C) / Q
        self.parts = [make(item) for item in ir["parts"]]
        self._logic(ir)
        for part in self.parts:
            if not isinstance(part, Part):
                raise CircuitError("WRONG_DOMAIN", f"{part.type} is not part of a circuit", part.path, "type")
        if not self.parts:
            raise CircuitError("NO_CIRCUIT", "The model has no circuit", ir["model_id"], "elements", "model")
        self._nodes(ir)
        self.alone = {}
        n = self.size
        self.G, self.C, self.sources = np.zeros((n + 1, n + 1)), np.zeros((n + 1, n + 1)), []
        self.devices, self.places = [], []
        self.time, self.signals = 0.0, None
        self.switching = [p for p in self.parts if p.modes]
        self.mode, self.fixed_part, self._by_mode, self.offset = (), None, {}, np.zeros(n + 1)
        for part in self.parts:
            part.stamp(Stamps(self, part, self.index[part.path]))
            if part.inputs or part.outputs:
                part.sense(Stamps(self, part, self.index[part.path]))
            if isinstance(part, devices.Device):
                self._warm(part)
                self.devices.append(part)
                idx = [self.index[part.path][k] for k in part.pins]
                self.places.append(idx)
        if any(p.inputs or p.outputs for p in self.parts) or ir["blocks"]:
            from .signals import Signals
            self.signals = Signals(ir, self)
            self.devices.append(self.signals)
            self.places.append(self.signals.rows)
        self.set_mode(tuple(0 for _ in self.switching))
        width = self.size + 1
        self.at_rows = np.array([k for idx in self.places for k in idx], dtype=int)
        self.at_slopes = np.array([r * width + c for idx in self.places for r in idx for c in idx], dtype=int)
        self.storing = any(d.stores for d in self.devices)
        self.pins = []                                       # charge at every pin of the devices, from the last call of load
        counts = np.cumsum([0, *(len(idx) for idx in self.places)]).tolist()
        self.first_pin = {d.path: k for d, k in zip(self.devices, counts, strict=False)}
        self._inverse = None
        self.linear = not self.devices
        self.steep = any(d.steep for d in self.devices)
        self.nothing = np.zeros((n + 1, n + 1))
        self.dynamic = bool(self.C.any()) or any(d.stores for d in self.devices)
        self.source_parts = {id(p): p for _, _, p in self.sources}.values()

    def _logic(self, ir):
        """Takes the digital parts out and keeps the pins. The equations know nothing of them but voltages and resistances."""
        from qe_circuit.digital import study
        self.logic, self.takers, self.givers = None, [], []
        if not any("digital" in p.terminals.values() for p in self.parts):
            return
        self.logic = study.build(ir, self.parts)
        self.parts = [p for p in self.parts if not study.is_logic(p)]
        ends = {tuple(e): n["id"] for n in ir["nodes"] if n["kind"] == "digital" for e in n["terminals"]}
        for part in self.parts:
            for t in [t for t, kind in part.terminals.items() if kind == "digital"]:
                name = ends.get((part.path, t), f"{part.path}.{t}")       # an open end is a node of its own
                part.node = self.logic.nodes.get(name) or self.logic.add_node(name)
                part.terminals = {k: v for k, v in part.terminals.items() if k != t}
            if hasattr(part, "limits"):
                if part.node.owner is not None:
                    raise CircuitError("TWO_PINS", f"{short(part.path)} and {short(part.node.owner.path)} both read a voltage for {short(part.node.name)}; a digital node has one pin", part.path, "terminals")
                part.node.owner = part
                self.takers.append(part)
            if hasattr(part, "drive"):
                self.givers.append(part)

    def _warm(self, part):
        """Values of a device at its own temperature. So cold or so hot that a current is no number any more, its law says nothing."""
        kelvin = self.temperature + part.p.get("temperature_offset", 0.0) + ZERO_C
        good = 0 < kelvin < math.inf
        if good:
            try:
                part.prepare(self.temperature, self.vt, self.gmin)
                good = 0 < getattr(part, "isat", 1.0) < math.inf
            except (ZeroDivisionError, OverflowError, ValueError):
                good = False
        if not good:
            where = (part.path, "temperature_offset") if part.p.get("temperature_offset") else ("study", "temperature", "study")
            raise CircuitError("DEVICE_TEMPERATURE", f"{part.path} would be at {kelvin:.6g} K. With its fields the law of the device gives no current there", *where)

    def _nodes(self, ir):
        at, grounded = {}, set()
        by_path = {p.path: p for p in self.parts}
        for node in ir["nodes"]:
            if node["kind"] == "digital" and self.logic is not None:
                continue
            if node["kind"] not in ("electrical", "rotational"):
                raise CircuitError("WRONG_DOMAIN", f"Node {node['id']} is {node['kind']}; this engine solves electrical and rotational nodes", node["id"], "kind", "nodes")
            for path, terminal in node["terminals"]:
                at[(path, terminal)] = node["id"]
                if path in by_path and by_path[path].type == "ground":
                    grounded.add(node["id"])
        known = {n["id"] for n in ir["nodes"]}
        for part in self.parts:
            for terminal in part.terminals:
                if (part.path, terminal) not in at:                    # an open end is a node of its own, also when a node has its name already
                    name = f"{part.path}.{terminal}"
                    while name in known:
                        name += "'"
                    known.add(name)
                    at[(part.path, terminal)] = name
            if part.type == "ground":
                grounded.add(at[(part.path, "t")])                                   # also one that is joined to nothing
        self.at = at
        self.holders = [p for p in self.parts if p.source_of]
        self.metal = [(p, None, a, b) for p in self.parts for a, b in p.wires]
        # A node of a shaft carries a speed and passes torques, where a node of wires carries a voltage and passes currents.
        self.turning = {at[(p.path, t)] for p in self.parts for t, kind in p.terminals.items() if kind == "rotational"}
        if not grounded and any(kind == "electrical" for p in self.parts for kind in p.terminals.values()):
            raise CircuitError("NO_GROUND", "The circuit has no ground. Voltages are differences, so one node must be named 0 V: add a ground.", ir["model_id"], "elements", "model")
        nodes = [n for n in dict.fromkeys(at[(p.path, t)] for p in self.parts for t in p.terminals) if n not in grounded]
        # The name of an unknown is for people. Its place is what counts, because a node may have the name of something inside a part.
        self.unknowns, inner = [("v", n) for n in nodes], {p.path: {} for p in self.parts}
        for part in self.parts:
            for k in part.internal:
                inner[part.path][k] = len(self.unknowns)
                self.unknowns.append(("v", f"{part.path}.{k}"))
        self.voltages = len(self.unknowns)
        # States of signals and the lines between signals and parts are unknowns like any other; they have no currents.
        self.blocks = build(ir)
        states = [f"{b.path}.x{k + 1}" for b in self.blocks for k in range(len(b.x0))]
        self.unknowns += [("x", s) for s in states]
        for part in self.parts:
            for k in (*part.inputs, *part.outputs):
                inner[part.path][k] = len(self.unknowns)
                self.unknowns.append(("s", f"{part.path}.{k}"))
        for part in self.parts:
            for b in part.branches:
                inner[part.path][b] = len(self.unknowns)
                self.unknowns.append(("i", f"{part.path}.{b}" if len(part.branches) > 1 else part.path))
        self.size = len(self.unknowns)
        self.node = {n: k for k, n in enumerate(nodes)} | dict.fromkeys(grounded, self.size)
        self.index = {}
        for part in self.parts:
            own = {t: self.node[at[(part.path, t)]] for t in part.terminals}
            own |= inner[part.path]
            own["ground"] = self.size
            self.index[part.path] = own

    def power(self, part, now):
        """What a part takes from the circuit at one instant: the sum of voltage times current over all its terminals.

        Nodes inside a part add nothing, because their currents add up to zero. Coils and capacitors take and give back.
        """
        if part.path not in self.alone:
            self.alone[part.path] = alone = _Alone(self, part)
            part.stamp(alone)
        alone, z, dz, total, top = self.alone[part.path], now.z, now.dz, 0.0, self.voltages
        for row, column, value in alone.shares:
            if row < top:
                total += z[row] * value * z[column]
        for row, column, value in alone.stored:
            if row < top:
                total += z[row] * value * dz[column]
        for row, sign in alone.given:
            if row < top:
                total += z[row] * sign * now.source(part)
        if part.modes:
            k = self.switching.index(part)
            for row, column, value in self.shares[k][self.mode[k]][0]:
                if row < top:
                    total += z[row] * value * z[column]
        if isinstance(part, devices.Device):
            idx = self.places[self.devices.index(part)]
            v = [float(z[k]) for k in idx]
            i, _, _, c, _, _ = part.load(v, part.settled(v) if part.settled else None, 0.0)
            for j, row in enumerate(idx):
                flow = i[j] + (now.charging(part, j) if now.flow is not None else sum(c[j * len(idx) + k] * dz[column] for k, column in enumerate(idx)) if c is not None else 0.0)
                if row < top:
                    total += z[row] * flow
        return float(total)

    def name(self, k):
        kind, name = self.unknowns[k]
        return f"{'w' if k < self.voltages and name in self.turning else kind}({name.partition('/')[2] or name})"

    # ---- modes of switches -----------------------------------------------------------------------------------------------------------

    def set_mode(self, mode):
        """Puts the equations of these modes in place. Each combination is added up once and kept."""
        if mode == self.mode and self.fixed_part is not None:
            return
        if self.fixed_part is None:
            self.fixed_part = self.G.copy()
            self.shares = []
            for part in self.switching:
                rows = []
                for m in range(len(part.modes)):
                    note = _Alone(self, part)
                    part.stamp_mode(note, m)
                    rows.append((note.shares, note.given))
                self.shares.append(rows)
        if mode not in self._by_mode:
            if len(self._by_mode) > 4096:
                self._by_mode.clear()
            g, offset = self.fixed_part.copy(), np.zeros(self.size + 1)
            for part, rows, m in zip(self.switching, self.shares, mode, strict=True):
                for r, c, v in rows[m][0]:
                    g[r, c] += v
                for r, v in rows[m][1]:
                    offset[r] += v
            self._by_mode[mode] = g, offset
        self.G, self.offset = self._by_mode[mode]
        self.mode = mode

    def ring(self, mode, source, passes):
        """[(part, along)] of a way from the plus to the minus end of a source, or () without one. There is no limit to the current then.

        The way uses wires and the closed parts for which passes(part, mode, along) holds. `along` tells whether the current of the source
        would pass the part from p to n.
        """
        closed = [(p, m, a, b) for p, m in zip(self.switching, mode, strict=True) for a, b in p.joins(m)]
        if not closed:
            return ()
        chain = {}
        for part, m, a, b in [*closed, *self.metal]:
            a, b = self.index[part.path][a], self.index[part.path][b]
            for start, end, along in ((a, b, True), (b, a, False)):
                if m is None or passes(part, m, along):
                    chain.setdefault(start, []).append((end, (part, along)))
        for p, n in source.source_of:
            way = _path(chain, self.index[source.path][p], self.index[source.path][n])
            if way:
                return way
        return ()

    # ---- values ------------------------------------------------------------------------------------------------------------------

    def first_guess(self):
        """Zeros, except for the lines from the signal side: a duty of 0 would hide one side of a converter from the search."""
        z = np.zeros(self.size + 1)
        if self.signals:
            g = self.signals
            z[g.u_rows] = g.evaluate(g.state.x, np.zeros(g.y).tolist())[g.n:]
        return z

    def driven(self, t, after=True, scale=1.0):
        """The part of the equations that the sources give at time t."""
        s = self.offset * scale
        for row, sign, part in self.sources:
            s[row] += sign * scale * part.shape_.value(t, after)
        return s

    def load(self, z, used, gmin=0.0):
        """Currents and charges of the nonlinear parts with their slopes, at the voltages `used` or, where a part limits them, nearer ones.

        Returns (i, q, Gx, Cx, used, limited). z has the ground value 0 at its end.
        """
        n = self.size + 1
        i, q, gx, cx = [], [], [], []
        now, limited = [], False
        values = z.tolist()
        for part, idx, old in zip(self.devices, self.places, used or [None] * len(self.devices), strict=True):
            v = [values[k] for k in idx]
            cur, g, cha, c, keep, cut = part.load(v, old, gmin)
            now.append(keep)
            limited |= cut
            i += cur
            gx += g
            if self.storing:
                q += cha if cha is not None else (0.0,) * len(idx)
                cx += c if c is not None else (0.0,) * len(g)

        self.pins = q

        def rows(x):
            return np.bincount(self.at_rows, x, n)

        def slopes(x):
            return np.bincount(self.at_slopes, x, n * n).reshape(n, n)
        nothing = self.nothing
        return rows(i), rows(q) if self.storing else nothing[0], slopes(gx), slopes(cx) if self.storing else nothing, now, limited

    def charging(self, z, used, dz):
        """The current that charges each pin of the devices when the unknowns change by `dz` per second."""
        out, values = [], z.tolist()
        for part, idx, u in zip(self.devices, self.places, used, strict=True):
            c = part.load([values[k] for k in idx], u, 0.0)[3]
            n = len(idx)
            out += [sum(c[j * n + k] * dz[column] for k, column in enumerate(idx) if column < len(dz)) if c is not None else 0.0 for j in range(n)]
        return np.array(out)

    def slope(self, z, used, rate):
        """What changes how fast when the charge of every row grows by `rate`: the change of the unknowns, then the charging current of each pin of the devices.

        Only voltages across a capacitance and currents through a coil have such a change. The others get the smallest one, which nothing reads.
        """
        n = self.size
        if self._inverse is None or self.storing:
            c = (self.C + (self.load(z, used)[3] if self.storing else 0.0))[:n, :n]
            scale = np.abs(np.diag(c))
            scale = np.where(scale > 0, 1 / np.sqrt(np.where(scale > 0, scale, 1.0)), 0.0)      # picofarads beside farads
            self._inverse = scale[:, None] * np.linalg.pinv(scale[:, None] * c * scale, rcond=1e-12) * scale
        dz = self._inverse @ rate[:n]
        return np.concatenate([dz, self.charging(z, used, dz)]) if self.storing else dz

    # ---- what the drawing alone says -------------------------------------------------------------------------------------------------

    def check_structure(self, given_start=False):
        """Faults that can be seen without numbers, named by node and part."""
        root = {}

        def find(a):
            while root.setdefault(a, a) != a:
                a = root[a]
            return a
        ground = "ground"
        at = {k: ground if self.node[n] == self.size else n for k, n in self.at.items()}

        def where(part, terminal):
            return ground if terminal == "ground" else at.get((part.path, terminal), (part.path, terminal))
        # A ring of parts that each give a voltage.
        chain = {}
        for part in self.parts:
            for a, b in part.fixes:
                if given_start and part.type in ("inductor", "coupled_inductors"):
                    continue
                a, b = where(part, a), where(part, b)
                if find(a) == find(b):
                    ring = _path(chain, a, b)
                    names = sorted({short(p.path) for p in [part, *ring]})
                    message = (f"Both ends of {short(part.path)} are the same node" if a == b else
                               f"{', '.join(names)} form a ring in which every part gives a voltage. " + ("At rest a coil is a wire. " if any("induct" in p.type for p in [part, *ring]) else "")
                               + "Their currents have no single answer: add a resistance.")
                    raise CircuitError("VOLTAGE_LOOP", message, part.path, "terminals")
                root[find(a)] = find(b)
                chain.setdefault(a, []).append((b, part))
                chain.setdefault(b, []).append((a, part))
        # Nodes that no direct current reaches.
        root.clear()
        for part in self.parts:
            for a, b in part.conducts:
                if given_start and part.type in ("inductor", "coupled_inductors"):
                    continue
                root[find(where(part, a))] = find(where(part, b))
            if given_start and part.type == "capacitor":
                root[find(where(part, "p"))] = find(where(part, "n"))
        loose = {}
        for (path, terminal), node in at.items():
            if find(node) != find(ground):
                loose.setdefault(find(node), []).append((node, path, terminal))
        if loose and not given_start and not self._determined_by_control(loose):
            _, members = min(loose.items())
            nodes, touching = sorted({short(m[0]) for m in members}), sorted({short(m[1]) for m in members})
            raise CircuitError("FLOATING", f"No direct current can reach {'node' if len(nodes) == 1 else 'nodes'} {', '.join(nodes[:6])} from ground (parts there: {', '.join(touching[:8])}). "
                               "A capacitor, a current source and a control input carry none. Its voltage has no single answer: add a large resistance to ground.",
                               members[0][0], "terminals", "nodes")

    def _determined_by_control(self, loose):
        """True when controlled currents into the loose nodes give them one answer all the same, such as i = g v at the node itself.

        The matrix decides. Transistors stand in it with slopes by chance: a pin without a direct current has a row of zeros, and every
        row and column adds up to zero, as for any part that only sees differences of voltages.
        """
        touched = {path for members in loose.values() for _, path, terminal in members if terminal in ("p", "n")}
        if not any(p.path in touched and p.type in ("vccs", "cccs", "controlled_current") for p in self.parts):
            return False
        n, chance = self.size, np.random.default_rng(1)
        a = self.G.copy()
        for part, index in zip(self.devices, self.places, strict=True):
            if part is self.signals:                       # a controller may close the loop: its slopes are real ones, at values by chance
                g = np.array(part.load(chance.uniform(0.5, 1.5, len(index)), None, 0.0)[1]).reshape(len(index), len(index))
                np.add.at(a, np.ix_(index, index), g)
                continue
            carrying = {k for pair in part.conducts for k in pair}
            rows = [k for k, pin in enumerate(part.pins) if pin in carrying or pin not in part.terminals]
            g = chance.uniform(0.5, 1.5, (len(index), len(index)))
            g -= g.mean(axis=1, keepdims=True)
            g[rows] -= g[rows].mean(axis=0) if len(rows) > 1 else 0.0
            np.add.at(a, np.ix_([index[k] for k in rows], index), g[rows])
        return not truly_singular(a[:n, :n])

    def explain_singular(self, a):
        """Names the unknowns of a matrix that has no single solution."""
        scale = np.abs(a).max(axis=1, keepdims=True)
        empty = np.flatnonzero(scale[:, 0] == 0)
        if len(empty):
            return CircuitError("SINGULAR", f"Nothing determines {self.name(int(empty[0]))}", self.unknowns[int(empty[0])][1], "terminals", "nodes")
        u, _, vt = np.linalg.svd(a / scale)
        free = [k for k in np.argsort(-np.abs(vt[-1]))[:6] if abs(vt[-1][k]) > 0.05]
        rows = [k for k in np.argsort(-np.abs(u[:, -1]))[:6] if abs(u[k, -1]) > 0.05]
        return CircuitError("SINGULAR", f"The circuit has no single solution. These can change together without breaking an equation: {', '.join(self.name(int(k)) for k in free)}. "
                            f"The equations that contradict or repeat each other belong to: {', '.join(self.name(int(k)) for k in rows)}. "
                            "Usual reasons: an ideal amplifier without feedback, or sources that work against each other.", self.unknowns[int(free[0])][1], "terminals", "nodes")


def short(path):
    return path.partition("/")[2] or path


def _path(chain, a, b):
    """Parts on the way from a to b."""
    seen, work = {a: ()}, [a]
    while work:
        here = work.pop()
        for there, part in chain.get(here, ()):
            if there not in seen:
                seen[there] = (*seen[here], part)
                work.append(there)
    return seen.get(b, ())


class Now:
    """Readings of one instant for one part. `rate` is a slope as System.slope gives it; without the part for the pins, their currents come from the change of the voltages."""
    computed = None

    def __init__(self, system, z, rate=None, t=0.0, after=True):
        self.system, self.z, self.t, self.after = system, np.append(z, 0.0) if len(z) == system.size else z, t, after
        self.dz = np.append(rate[: system.size], 0.0) if rate is not None else np.zeros(system.size + 1)
        self.flow = rate[system.size :] if rate is not None and len(rate) > system.size else None
        self.kt = K * (system.temperature + ZERO_C)

    def of(self, part):
        self.index = self.system.index[part.path]
        self.part = part
        return self

    def v(self, a, b=None):
        return float(self.z[self.index[a]] - (self.z[self.index[b]] if b else 0.0))

    def charging(self, part, pin):
        return float(self.flow[self.system.first_pin[part.path] + pin])

    def rate(self, a, b):
        return float(self.dz[self.index[a]] - self.dz[self.index[b]])

    def x(self, name):
        return float(self.z[self.index[name]])

    def source(self, part):
        return part.shape_.value(self.t, self.after)

    def lines(self):
        """All signals of the block side at this instant, computed once."""
        if self.computed is None:
            self.system.time = self.t
            self.computed = self.system.signals.look(self.z)
        return self.computed
