"""Harmonic load flow and frequency scan (WP-3.24).

    1. fundamental load flow -> current and angle of every distorting load
    2. for each order h: build Y(h), inject -I(h), solve Y(h) V(h) = I(h)
    3. distortion of every voltage, harmonic current of every branch and capacitor
    4. scan: driving-point impedance at chosen terminals over a range of orders; its peaks are parallel resonances

Models, Arrillaga and Watson, Power System Harmonics, 2nd ed (2003): loads as R and X in parallel, equations 7.88 and
7.89, pages 299 to 300; total harmonic distortion, section 1.3.3. Series elements keep R and get h X, which leaves out
skin effect and so gives resonance peaks that are too high rather than too low.
"""
import math

import numpy as np
from qe_core.validation import Diagnostic
from scipy.optimize import minimize_scalar
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

from qe_power.native.core.network import CONNECTIONS, pi_branch
from qe_power.native.fault.sources import sources_of
from qe_power.native.guard import above
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.study import StudyError, axis, chart, column, fact, prepared, table

ASSUMPTIONS = [
    "Balanced network. Orders 5, 11, 17 rotate backwards and turn the other way in a phase-shifting transformer; multiples of 3 are refused",
    "Distorting loads are fixed current sources set by the fundamental load flow; the distorted voltage does not change them",
    "Resistance does not rise with frequency, so a resonance peak is drawn too high rather than too low",
    "Grids and machines are their subtransient impedance at each order, motors their locked-rotor impedance, converters an open circuit",
    "A frequency scan follows the positive sequence",
]


class _Harmonics:
    def __init__(self, model, command, grid_ids):
        self.snapshot, self.notes = prepared(model, grid_ids)
        self.command, self.base = command, self.snapshot.base_mva
        sources = sources_of(model, self.snapshot, command["grid_level"], lambda kv: 1.0, False)
        if sources.diagnostics:
            raise StudyError(diagnostics=sources.diagnostics)
        self.sources = [s for s in sources.value if s.z1 is not None]
        distorting = {s["load_id"] for s in command["sources"]}
        self.loads, self.distorting = [], {}
        for row in model["loads"]:
            node = self.snapshot.terminal_to_node.get(row["bus"]["terminal"])
            if node is None or row.get("out_of_service"):
                if row["id"] in distorting:
                    raise StudyError(f"{row['id']} is not in service in this study, so it draws no harmonic current")
                continue
            if row["id"] in distorting:
                self.distorting[row["id"]] = node, row
            elif command["load_model"] == "parallel":
                self.loads.append((node, row["p_mw"] / self.base, row["q_mvar"] / self.base))

    def matrix(self, order, backwards=False):
        """Nodal admittance at one order. The factor of a network without a path to earth would be singular."""
        rows, cols, values, stamps = [], [], [], []
        for b in self.snapshot.branches:
            z = complex(b.series_z_pu.real, b.series_z_pu.imag * order)
            stamp = pi_branch(b.id, b.i, b.j, z, b.charge_b_pu * order, b.tap_ratio, -b.shift_rad if backwards else b.shift_rad).stamp
            stamps.append(stamp)
            rows += (b.i, b.i, b.j, b.j)
            cols += (b.i, b.j, b.i, b.j)
            values += stamp

        def earth(node, y):
            rows.append(node)
            cols.append(node)
            values.append(y)

        for s in self.sources:
            earth(s.node, 1 / complex(s.z1.real, s.z1.imag * order))
        for node, y in self.snapshot.shunts:
            earth(node, self.shunt(y, order))
        for node, p, q in self.loads:
            earth(node, self.shunt(complex(p, -q), order))
        size = len(self.snapshot.node_ids)
        return splu(coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsc()), stamps

    @staticmethod
    def shunt(y, order):
        """A capacitor passes more current at higher order, a reactor less, a resistor the same."""
        return complex(y.real, y.imag * order if y.imag > 0 else y.imag / order)

    def driving_point(self, order, node):
        """Impedance in ohm seen from one node."""
        unit = np.zeros(len(self.snapshot.node_ids), dtype=complex)
        unit[node] = 1
        return self.matrix(order)[0].solve(unit)[node] * self.snapshot.nominal_kv[node] ** 2 / self.base


def _scan(net, command):
    nodes = {}
    for name in command["scan_terminal_ids"]:
        if name not in net.snapshot.terminal_to_node:
            raise StudyError(f"{name} is not in service in this study")
        nodes[name] = net.snapshot.terminal_to_node[name]
    count = int(round((command["scan_to"] - command["scan_from"]) / command["scan_step"])) + 1
    orders = command["scan_from"] + command["scan_step"] * np.arange(count)
    impedance = {name: np.empty(count, dtype=complex) for name in nodes}
    for k, order in enumerate(orders if nodes else ()):
        factor, _ = net.matrix(order)
        for name, node in nodes.items():
            unit = np.zeros(len(net.snapshot.node_ids), dtype=complex)
            unit[node] = 1
            impedance[name][k] = factor.solve(unit)[node] * net.snapshot.nominal_kv[node] ** 2 / net.base
    return orders, impedance


def _peaks(net, orders, impedance):
    """Local maxima of the scan, each solved again between its neighbours, because a sharp peak hides between the steps."""
    found = []
    for name, z in impedance.items():
        size, node = np.abs(z), net.snapshot.terminal_to_node[name]
        for k in range(1, len(size) - 1):
            if size[k - 1] < size[k] >= size[k + 1]:
                best = minimize_scalar(lambda order, at=node: -abs(net.driving_point(order, at)), bounds=(orders[k - 1], orders[k + 1]), method="bounded", options={"xatol": 1e-7})
                found.append((name, float(best.x), float(-best.fun)))
    return found


def harmonic_study(model, command, grid_ids, progress):
    net = _Harmonics(model, command, grid_ids)
    snapshot, base = net.snapshot, net.base
    options = Options(1e-6, 50, automatic_tap_adjustment="off")
    solved = solve_nr(snapshot, options)
    if solved.status != "converged":
        raise StudyError("The fundamental load flow does not converge for every terminal: " + "; ".join(solved.diagnostics))
    first, orders = solved.voltage, sorted({e["order"] for s in command["sources"] for e in s["spectrum"]})
    amperes = base / math.sqrt(3) / snapshot.nominal_kv
    drawn = {}
    for name, (node, row) in net.distorting.items():
        demand = _demand(row, abs(first[node]))
        drawn[name] = node, np.conj(demand / base / first[node])
    voltages, flows, bank = {}, {}, {}
    for k, order in enumerate(orders, 1):
        injected = np.zeros(len(snapshot.node_ids), dtype=complex)
        for source in command["sources"]:
            node, fundamental = drawn[source["load_id"]]
            for entry in source["spectrum"]:
                if entry["order"] == order:
                    # In time the harmonic is tied to the fundamental, so its angle turns h times as fast.
                    angle = order * np.angle(fundamental) + math.radians(entry["angle_degree"])
                    injected[node] -= abs(fundamental) * entry["percent"] / 100 * np.exp(1j * angle)
        factor, stamps = net.matrix(order, backwards=order % 3 == 2)
        voltages[order] = v = factor.solve(injected)
        if not np.all(np.isfinite(v)):
            raise StudyError(f"The network has no solution at order {order}")
        flows[order] = [(a * v[b.i] + c * v[b.j], d * v[b.i] + e * v[b.j]) for b, (a, c, d, e) in zip(snapshot.branches, stamps, strict=True)]
        bank[order] = [abs(net.shunt(y, order) * v[node]) for node, y in snapshot.shunts]
        progress(k, len(orders), f"order {order}")
    scanned, impedance = _scan(net, command)
    return _present(model, net, command, first, solved, orders, amperes, voltages, flows, scanned, impedance), net.notes + _open_ends(net)


def _demand(row, magnitude):
    """Complex demand of one load in MVA at a voltage, as the load flow models it."""
    p, q = row["p_mw"], row["q_mvar"]
    if row["model"] == "exponential":
        return complex(p * magnitude ** row["p_exponent"], q * magnitude ** row["q_exponent"])
    if row["model"] == "zip":
        powers = (magnitude ** 2, magnitude, 1)
        return complex(p * sum(a * b for a, b in zip(row["p_zip"], powers, strict=True)), q * sum(a * b for a, b in zip(row["q_zip"], powers, strict=True)))
    return complex(p, q) * magnitude ** {"constant_impedance": 2, "constant_current": 1, "constant_power": 0}[row["model"]]


def _open_ends(net):
    if net.command["grid_level"] == "max":
        return []
    return [Diagnostic("MOTORS_LEFT_OUT", "Motors are left out at the minimum fault level, so they give no damping", {"element_type": "command", "element_id": net.command["id"], "field": "grid_level"}, "warning")]


def _present(model, net, command, first, solved, orders, amperes, voltages, flows, scanned, impedance):
    snapshot, limit = net.snapshot, command["thd_limit_percent"]
    rows, violations = [], []
    for name, node in snapshot.terminal_to_node.items():
        shares = [100 * float(abs(voltages[h][node]) / abs(first[node])) for h in orders]
        thd = math.hypot(*shares) if shares else 0.0
        worst = orders[int(np.argmax(shares))] if shares and max(shares) > 0 else None
        rows.append((name, [name, float(abs(first[node])), thd, None if worst is None else str(worst), *shares]))
        if limit is not None and above(thd, limit):
            violations.append({"element_id": name, "kind": "voltage distortion", "value": thd, "limit": limit, "unit": "%"})
    currents = []
    for k, b in enumerate(snapshot.branches):
        sides = (b.id.split("#")[1], None) if "#" in b.id else CONNECTIONS[b.kind]
        flow = solved.flows[b.id]
        for end, (side, node, letter) in enumerate(((sides[0], b.i, "from"), (sides[1], b.j, "to"))):
            if side is None:
                continue
            fundamental = math.hypot(flow[f"{letter}_mw"], flow[f"{letter}_mvar"]) / net.base / abs(first[node]) * amperes[node] * 1000
            parts = [float(abs(flows[h][k][end]) * amperes[node] * 1000) for h in orders]
            total = math.hypot(*parts) if parts else 0.0
            currents.append((b.element, [b.element, side, float(fundamental), total, math.hypot(fundamental, total), *parts]))
    shunts = []
    for row in model["shunts"]:
        node = snapshot.terminal_to_node.get(row["bus"]["terminal"])
        if node is None or row.get("out_of_service"):
            continue
        y = row.get("steps_on", row.get("steps_max", 1)) * complex(row["p_mw"], -row["q_mvar"]) / net.base
        fundamental = float(abs(y * first[node]) * amperes[node] * 1000)
        parts = [float(abs(net.shunt(y, h) * voltages[h][node]) * amperes[node] * 1000) for h in orders]
        rated = float(abs(y) * amperes[node] * 1000)
        true = math.hypot(fundamental, *parts)
        shunts.append((row["id"], [row["name"], fundamental, math.hypot(*parts) if parts else 0.0, true, 100 * true / rated if rated else None]))
    peaks = _peaks(net, scanned, impedance)
    columns = [column(f"h = {h}", "%", 2) for h in orders]
    worst = max((r for r in rows), key=lambda r: r[1][2], default=None)
    result = {
        "method": "current_injection", "limits_checked": limit is not None and bool(orders), "violations": violations,
        "summary": [fact("Highest voltage distortion", worst[1][2], "%", 2), fact("at", worst[1][0])] if worst and orders else [],
        "tables": [], "charts": [], "assumptions": ASSUMPTIONS,
        "working": ["Y(h) V(h) = -I(h)", "THD = sqrt(sum of V(h)^2) / V(1)", "Zh = R + j h X, Bh = h B"],
    }
    if orders:
        result["tables"] += [
            table("Voltage distortion", [column("Terminal"), column("Fundamental", "pu", 4), column("THD", "%", 2), column("Largest order"), *columns], rows, "Percent of the fundamental voltage at the same terminal."),
            table("Branch currents", [column("Element"), column("Side"), column("Fundamental", "A", 1), column("Harmonics", "A", 1), column("Total rms", "A", 1), *[column(f"h = {h}", "A", 1) for h in orders]], currents),
        ]
        if shunts:
            result["tables"].append(table("Shunt banks", [column("Bank"), column("Fundamental", "A", 1), column("Harmonics", "A", 1), column("Total rms", "A", 1), column("of rated current", "%", 1)], shunts,
                                          "Compare with the overload the maker allows. Rated current is that of the steps switched on, at nominal voltage."))
    if impedance:
        result["tables"].append(table("Parallel resonances", [column("Terminal"), column("Order", "", 2), column("Impedance", "ohm", 2)], [(name, [name, order, size]) for name, order, size in peaks],
                                      "Peaks of the driving-point impedance. A distorting load near one of these orders raises the voltage distortion."))
        result["charts"].append(chart("Driving-point impedance", axis("Harmonic order"), axis("Impedance", "ohm"), [(name, scanned, np.abs(z)) for name, z in impedance.items()]))
    return result
