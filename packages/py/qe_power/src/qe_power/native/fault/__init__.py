"""Short-circuit currents on network v1 by the method of symmetrical components (WP-3.20).

Classical method: every source is a voltage behind its subtransient impedance and the
network before the fault is at one voltage with no load. The method iec60909 (WP-3.21)
uses the same equations on corrected data and adds the currents derived from Ik''.

    build and factor Y1, Y2 and Y0
    for each faulted node k:
        Z1, Z2, Z0 = diagonal elements of the inverses     # one sparse solve each
        I1, I2, I0 = the three networks joined as the fault demands
        dVm        = -(column k of inverse m) * Im          # change of every node voltage
        flows      = element stamps times dVm, then back to phases a, b, c

The equations are derived, with a case worked by hand, in
docs/learning/sequence-networks-and-faults.md.
"""
import math

import numpy as np
from qe_core.power import apply_scenario
from qe_core.studies.shortcircuit import validate_shortcircuit_command
from qe_core.validation import Diagnostic, diagnostic

from qe_power.native.core import compile_model
from qe_power.native.core.equipment import resolve, with_tolerance
from qe_power.native.core.network import CONNECTIONS
from qe_power.native.guard import guarded
from qe_power.native.loadflow.islands import start_angles
from qe_power.native.loadflow.register import provenance

from . import iec60909
from .network import FaultNetwork, at_frequency
from .sources import sources_of
from .zero import _same, zero_parts

TURN = np.exp(2j * np.pi / 3)
PHASES = np.array([[1, 1, 1], [1, TURN ** 2, TURN], [1, TURN, TURN ** 2]])  # columns: zero, positive, negative
EARTH = ("phase_to_earth", "two_phase_to_earth")
VOLTAGE_ROWS = 10_000  # places times terminals; more would fill a result with tens of megabytes
EQUATIONS = {
    "three_phase": "I1 = V / (Z1 + Zf)",
    "phase_to_phase": "I1 = V / (Z1 + Z2 + Zf), I2 = -I1",
    "phase_to_earth": "I1 = I2 = I0 = V / (Z1 + Z2 + Z0 + 3 Zf)",
    "two_phase_to_earth": "I1 = V / (Z1 + Z2 (Z0 + 3 Zf) / (Z2 + Z0 + 3 Zf))",
}


def sequence_currents(fault_type, voltage, z1, z2, z0, zf):
    """(I1, I2, I0). z0 None means that no path to earth exists."""
    if fault_type == "three_phase":
        return voltage / (z1 + zf), 0j, 0j
    if fault_type == "phase_to_earth":
        if z0 is None:
            return 0j, 0j, 0j
        current = voltage / (z1 + z2 + z0 + 3 * zf)
        return current, current, current
    if fault_type == "phase_to_phase":
        current = voltage / (z1 + z2 + zf)
        return current, -current, 0j
    if z0 is None:  # no current returns through earth: the two phases feed each other
        current = voltage / (z1 + z2)
        return current, -current, 0j
    zx = z0 + 3 * zf
    current = voltage / (z1 + z2 * zx / (z2 + zx))
    return current, -current * zx / (z2 + zx), -current * z2 / (z2 + zx)


def _phasor(value):
    return {"magnitude": float(abs(value)), "degree": float(np.degrees(np.angle(value))) if abs(value) > 1e-12 else 0.0}


def _phases(zero, one, two, scale=1.0):
    a, b, c = PHASES @ np.array([zero, one, two]) * scale
    return {"i_a": _phasor(a), "i_b": _phasor(b), "i_c": _phasor(c), "earth": _phasor(3 * zero * scale)}


def _seen(network, node, earth):
    """(Z1, Z2, Z0) looking into the network from one node; Z0 None without a path to earth."""
    zero = network.zero_at(node)[1] if earth else None
    return network.one.solve({node: 1})[node], network.two.solve({node: 1})[node], zero.solve({node: 1})[node] if zero else None


class _Study:
    def __init__(self, network, command, voltage_at, every_voltage=True):
        self.network, self.command, self.voltage_at, self.every_voltage = network, command, voltage_at, every_voltage
        self.earth = command["fault_type"] in EARTH
        self.zf = complex(command.get("fault_r_ohm", 0), command.get("fault_x_ohm", 0))

    def fault(self, terminal):
        net, snapshot = self.network, self.network.snapshot
        node, base = snapshot.terminal_to_node[terminal], snapshot.base_mva
        kv = float(snapshot.nominal_kv[node])
        row = {"terminal_id": terminal, "status": "no_source", "nominal_kv": kv, "ik_ka": None, "ik_earth_ka": None, "sk_mva": None,
               "currents": None, "sequence_currents": None, "z1": None, "z2": None, "z0": None, "contributions": [], "sources": [],
               "remaining_voltages": [], "working": None, "iec": None}
        if node not in net.island_of:
            return row
        zbase, amperes = kv ** 2 / base, base / math.sqrt(3) / kv
        # Voltages before the fault: one magnitude everywhere, turned by the winding shifts.
        angles = start_angles(snapshot, node)
        before = self.voltage_at(kv) * np.exp(1j * (angles - angles[node]))
        converters = {}
        for s in net.sources:
            if s.current_pu and net.island_of.get(s.node) == net.island_of[node]:
                turn = before[s.node] / abs(before[s.node])
                converters[s.node] = converters.get(s.node, 0) - 1j * s.current_pu * turn
        lifted = net.one.solve(converters) if converters else np.zeros(len(before), dtype=complex)
        column1, column2 = net.one.solve({node: 1}), net.two.solve({node: 1})
        solved = net.zero_at(node)[1] if self.earth else None
        column0 = solved.solve({node: 1}) if solved else None
        z1, z2, z0 = column1[node], column2[node], column0[node] if solved else None
        voltage, zf = before[node] + lifted[node], self.zf / zbase
        i1, i2, i0 = sequence_currents(self.command["fault_type"], voltage, z1, z2, z0, zf)
        if not all(np.isfinite([i1, i2, i0])):
            raise ZeroDivisionError(f"The impedances at {terminal} add up to zero, so the current has no limit")
        change1, change2 = lifted - column1 * i1, -column2 * i2
        if solved:
            change0 = -column0 * i0
        elif self.earth:
            # Nothing flows to earth, so the fault moves the whole network instead: Va = 0, or Vb = Vc = 0.
            v1, v2 = before[node] + change1[node], change2[node]
            change0 = net.floating(node, -(v1 + v2) if self.command["fault_type"] == "phase_to_earth" else v1)
        else:
            change0 = np.zeros(len(before), dtype=complex)
        if self.command["fault_type"] == "three_phase":
            z2 = None  # not used
        currents = _phases(i0, i1, i2, amperes)
        largest = max(currents[p]["magnitude"] for p in ("i_a", "i_b", "i_c"))

        def ohms(z):
            return None if z is None else {"r_ohm": float(z.real * zbase), "x_ohm": float(z.imag * zbase)}

        def pair(z):
            return None if z is None else [float(z.real), float(z.imag)]

        row.update(
            status="solved", ik_ka=largest, ik_earth_ka=currents["earth"]["magnitude"], currents=currents,
            sk_mva=math.sqrt(3) * kv * largest if self.command["fault_type"] == "three_phase" else None,
            sequence_currents={"i1": _phasor(i1 * amperes), "i2": _phasor(i2 * amperes), "i0": _phasor(i0 * amperes)},
            z1=ohms(z1), z2=ohms(z2), z0=ohms(z0),
            contributions=self._contributions(node, (change0, change1, change2), amperes),
            sources=self._sources(node, (change0, change1, change2), before),
            remaining_voltages=[
                {"terminal_id": t, **{f"v{p}_pu": float(abs(v)) for p, v in zip("abc", PHASES @ np.array([change0[k], before[k] + change1[k], change2[k]]), strict=True)}}
                for t, k in snapshot.terminal_to_node.items() if net.island_of.get(k) == net.island_of[node] and (self.every_voltage or t == terminal)],
            working={"equation": EQUATIONS[self.command["fault_type"]], "voltage_pu": float(abs(voltage)), "base_mva": base, "base_kv": kv,
                     "base_ka": amperes, "z1_pu": pair(z1), "z2_pu": pair(z2), "z0_pu": pair(z0), "zf_pu": pair(zf), "i1_pu": float(abs(i1))})
        return row

    def _contributions(self, node, changes, amperes):
        """Current from each element at the faulted node, all sequences together."""
        net, found = self.network, {}
        change0, change1, change2 = changes

        def put(element, side, sequence, value):
            found.setdefault((element, side), [0j, 0j, 0j])[sequence] += value

        for branch, one, two in zip(net.snapshot.branches, net.stamps1, net.stamps2, strict=True):
            sides = (branch.id.split("#")[1], None) if "#" in branch.id else CONNECTIONS[branch.kind]
            for sequence, (a, b, c, d), change in ((1, one, change1), (2, two, change2)):
                if branch.i == node and sides[0]:
                    put(branch.element, sides[0], sequence, -(a * change[branch.i] + b * change[branch.j]))
                if branch.j == node and sides[1]:
                    put(branch.element, sides[1], sequence, -(c * change[branch.i] + d * change[branch.j]))
        for s in net.sources:
            if s.node == node:
                put(s.id, "bus", 1, -change1[node] / s.z1 if s.z1 is not None else -1j * s.current_pu)
                put(s.id, "bus", 2, -change2[node] / s.z2 if s.z1 is not None else 0j)
        for part in net.zero_at(node)[0] if self.earth else ():
            for k, at in enumerate(part.nodes if part.y is not None else ()):
                if at == node:
                    put(part.element, part.sides[k], 0, -sum(part.y[k, m] * change0[other] for m, other in enumerate(part.nodes)))
        return [{"element_id": element, "side": side, "currents": _phases(*values, amperes)} for (element, side), values in found.items()]

    def _sources(self, node, changes, before):
        """What each source delivers at its own terminal, anywhere in the island."""
        net, rows = self.network, []
        change0, change1, change2 = changes
        own = {p.element: p for p in net.zero_at(node)[0] if p.y is not None} if self.earth else {}
        for s in net.sources:
            if net.island_of.get(s.node) != net.island_of[node]:
                continue
            if s.z1 is None:
                one, two = -1j * s.current_pu * before[s.node] / abs(before[s.node]), 0j
            else:
                one, two = -change1[s.node] / s.z1, -change2[s.node] / s.z2
            zero = -own[s.id].y[0, 0] * change0[s.node] if s.id in own else 0j
            amperes = net.snapshot.base_mva / math.sqrt(3) / float(net.snapshot.nominal_kv[s.node])
            rows.append({"element_id": s.id, "terminal_id": s.terminal, "currents": _phases(zero, one, two, amperes)})
        return rows


class _Iec:
    """The derived currents of IEC 60909 for a study that already has its initial currents."""

    def __init__(self, study, model, snapshot, sources, frequency_hz):
        self.study, self.frequency_hz = study, frequency_hz
        scale = iec60909.EQUIVALENT_FREQUENCY
        self.squeeze = lambda z: complex(z.real, z.imag * scale)
        unbalanced, case = study.command["fault_type"] != "three_phase", study.command["case"]

        def build(shot, feeding, squeeze):
            # Zero-sequence data come from the unscaled sources; the squeeze is applied to the finished impedance.
            parts = zero_parts(model, snapshot, sources, case, squeeze) if study.earth else ()
            return FaultNetwork(shot, feeding, unbalanced, parts)

        self.at_equivalent = build(*at_frequency(snapshot, sources, scale), self.squeeze)
        quiet = [s for s in sources if s.kind != "asynchronous_machines"]
        self.without_motors = build(snapshot, quiet, _same) if len(quiet) < len(sources) else None

    def add(self, row):
        study, command = self.study, self.study.command
        snapshot, kind = study.network.snapshot, command["fault_type"]
        node, kv = snapshot.terminal_to_node[row["terminal_id"]], row["nominal_kv"]
        zf = study.zf * snapshot.base_mva / kv ** 2
        c = study.voltage_at(kv)
        first = sequence_currents(kind, 1.0, *_seen(self.at_equivalent, node, study.earth), self.squeeze(zf))[0]
        if first == 0:  # no earth-fault current at all, so nothing decays or peaks
            row["iec"] = None
            return
        quiet = row["ik_ka"]
        if self.without_motors is not None:
            quiet = 0.0
            if node in self.without_motors.island_of:
                i1, i2, i0 = sequence_currents(kind, c, *_seen(self.without_motors, node, study.earth), zf)
                quiet = max(abs(PHASES @ np.array([i0, i1, i2]))) * snapshot.base_mva / math.sqrt(3) / kv
        row["iec"] = iec60909.duties(command, {"c": c, "ik": row["ik_ka"], "z_c": 1 / first, "ik_without_motors": quiet,
                                               "machines": self._machines(row, node, kv, c)}, self.frequency_hz[row["terminal_id"]])

    def _machines(self, row, node, kv, c):
        snapshot, found = self.study.network.snapshot, []
        delivered = {s["element_id"]: s["currents"] for s in row["sources"]}
        angles = start_angles(snapshot, node)

        def phasor(p):
            return p["magnitude"] * np.exp(1j * np.radians(p["degree"]))

        total = phasor(row["currents"]["i_a"]) * kv
        for s in self.study.network.sources:
            if s.rated_ka is None or s.id not in delivered:
                continue
            currents, level = delivered[s.id], float(snapshot.nominal_kv[s.node])
            largest = max(currents[p]["magnitude"] for p in ("i_a", "i_b", "i_c"))
            # Seen from the fault: per unit through the transformers, and turned back by their winding shifts.
            seen = phasor(currents["i_a"]) * level * np.exp(-1j * (angles[s.node] - angles[node]))
            found.append({"id": s.id, "kind": s.kind, "ratio": largest / s.rated_ka, "mw_per_pole_pair": s.mw_per_pole_pair,
                          "share": seen / total if total else 0.0,
                          "drop": 1j * s.z1.imag * seen * math.sqrt(3) / snapshot.base_mva / c})
        return found


def _earth_problems(network, terminals):
    """Data a fault to earth needs at the chosen places, and what its absence would hide."""
    errors, warnings, seen = [], [], set()
    for terminal in terminals:
        node = network.snapshot.terminal_to_node[terminal]
        if node not in network.island_of:
            continue
        parts, solved, _, _ = network.zero_at(node)
        errors += [diagnostic("MISSING_EARTH_DATA", f"{p.element}: {p.missing}. An earth fault at {terminal} depends on it", p.kind, p.element, "short_circuit")
                   for p in parts if p.missing and p.element not in seen]
        seen |= {p.element for p in parts if p.missing}
        bare = [p for p in parts if p.kind == "lines" and p.charging is False]
        if any(p.missing for p in parts):
            continue
        if not any(p.to_earth for p in parts):
            errors += [diagnostic("MISSING_EARTH_DATA", f"{p.element}: Missing b0. {terminal} has no earthed neutral, so cable charging is the whole earth-fault current",
                                  "lines", p.element, "short_circuit") for p in bare if p.element not in seen]
            seen |= {p.element for p in bare}
            if solved is None and not bare:
                warnings.append(Diagnostic("NO_EARTH_PATH", f"Nothing connects {terminal} to earth, so a phase-to-earth fault draws no current and the healthy phases rise",
                                           {"element_type": "terminals", "element_id": terminal, "field": "id"}, "warning"))
        else:
            fresh = [p.element for p in bare if p.element not in seen]
            seen |= set(fresh)
            if fresh:
                warnings.append(Diagnostic("CHARGING_NEGLECTED", f"Charging current to earth is left out for {', '.join(fresh)}, because b0 is not given",
                                           {"element_type": "lines", "element_id": fresh[0], "field": "b0"}, "warning"))
    return errors, warnings


def _assumptions(command, units):
    if command["method"] == "iec60909":
        return iec60909.assumptions(command, units)
    texts = ["Voltage is the same everywhere before the fault; load, positive-sequence charging and shunts are neglected",
             "Sources are a voltage behind the subtransient impedance; no IEC 60909 correction factors, peak or thermal current"]
    if command["case"] == "min":
        texts.append("Motors and converters are left out, because they may be out of service when the current is lowest")
    else:
        texts.append("Converters feed their full limit current, purely reactive and in positive sequence, at any voltage")
    if command["fault_type"] != "three_phase":
        texts.append("Lines, transformers and motors have the same impedance in negative as in positive sequence, and a machine has one resistance in all three")
    if command["fault_type"] in EARTH:
        texts.append("Motors have no earthed star point, and a series reactor has the same impedance in zero sequence")
    return texts


def _solve_places(model, command, grid_ids, wanted, tick, lift=1.0):
    """(faults, notes) at the wanted places, or (None, diagnostics)."""
    iec = command["method"] == "iec60909"
    prepared = compile_model(model, grid_ids)
    if prepared.value is None:
        return None, prepared.diagnostics

    def voltage_at(kv):
        return iec60909.voltage_factor(kv, command["case"], command["lv_tolerance_percent"]) if iec else command["voltage_pu"]

    snapshot, notes = prepared.value, list(prepared.diagnostics)
    wanted = wanted(snapshot)
    unknown = [diagnostic("UNKNOWN_TERMINAL", f"{t} is not in service in this study", "terminals", t, "id") for t in wanted if t not in snapshot.terminal_to_node]
    sources = sources_of(model, snapshot, command["case"], voltage_at, command["fault_type"] != "three_phase")
    if unknown or sources.diagnostics:
        return None, [*unknown, *sources.diagnostics, *notes]
    earth = command["fault_type"] in EARTH
    unbalanced = command["fault_type"] != "three_phase"
    solved = FaultNetwork(snapshot, sources.value, unbalanced, zero_parts(model, snapshot, sources.value, command["case"]) if earth else ())
    if earth:
        errors, warnings = _earth_problems(solved, wanted)
        if errors:
            return None, [*errors, *notes]
        notes += warnings
    every_voltage = len(wanted) * len(snapshot.terminal_to_node) <= VOLTAGE_ROWS
    if not every_voltage:
        notes.append(Diagnostic("VOLTAGES_SHORTENED", f"Voltages during the fault are listed for the faulted terminal only, because {len(wanted)} places were chosen. Choose fewer places to see them all",
                                {"element_type": "network", "element_id": model["network_id"], "field": "terminal_ids"}, "warning"))
    grid_hz = {g["id"]: g["frequency_hz"] for g in model["grids"]}
    frequency = {t["id"]: grid_hz[t["grid_id"]] for t in model["terminals"]}
    study, faults = _Study(solved, command, lambda kv: lift * voltage_at(kv), every_voltage), []
    derived = _Iec(study, model, snapshot, sources.value, frequency) if iec else None
    for terminal in wanted:
        try:
            faults.append(study.fault(terminal))
            if derived and faults[-1]["status"] == "solved":
                derived.add(faults[-1])
                if faults[-1]["iec"]:
                    faults[-1]["iec"]["c"] /= lift  # the factor of the standard, without the ratio of the voltages
        except ZeroDivisionError as exc:
            return None, [diagnostic("RESONANT_FAULT", str(exc) or "The impedances add up to zero", "terminals", terminal, "id"), *notes]
        tick(terminal)
    return faults, notes


@guarded
def run_short_circuit(network, command, scenario_id=None, grid_ids=None, progress=None):
    """(result, diagnostics). The result is None when the study cannot be done."""
    problems = validate_shortcircuit_command(command)
    if problems:
        return None, problems
    model, problems = apply_scenario(network, scenario_id)
    problems = problems or validate_shortcircuit_command(command, model)
    if problems:
        return None, problems
    # The smallest impedance gives the largest current, and the other way round.
    iec, units = command["method"] == "iec60909", {}
    # IEC 60909 has its own rule for warm conductors in the minimum case: the temperature at the end of the fault.
    model = with_tolerance(model, -1 if command["case"] == "max" else 1, False if iec else None)
    if iec:
        units, problems = iec60909.power_station_units(model)
        if problems:
            return None, problems
    side_of = {t: name for name, (_, side) in units.items() for t in side}
    chosen = command["terminal_ids"]
    # Every study needs the network view first. Then one view per unit that has a fault on its generator side.
    views = [None, *dict.fromkeys(side_of[t] for t in chosen or side_of if t in side_of)]
    faults, notes, factors, done = [], [], [], [0]

    def tick(total):
        def step(terminal):
            done[0] += 1
            if progress:
                progress(done[0], total, terminal)
        return step

    for view in views:
        def wanted(snapshot, view=view):
            return [t for t in chosen or snapshot.terminal_to_node if side_of.get(t) == view]
        changed, added = model, []
        if iec:
            changed, added, problems = iec60909.corrected(model, command, units, view)
            if problems:
                return None, problems
        found, seen = _solve_places(changed, command, grid_ids, wanted, tick(len(chosen or model["terminals"])), iec60909.lift(model, units, view))
        if found is None:
            return None, seen
        faults += found
        notes += [n for n in seen if n not in notes]
        factors += [f for f in added if f not in factors] if found or view is None else []
    order = {t: k for k, t in enumerate(chosen or [t["id"] for t in model["terminals"]])}
    faults.sort(key=lambda f: order[f["terminal_id"]])
    notes += [Diagnostic("NO_FAULT_SOURCE", f"No source reaches {f['terminal_id']}, so no current is given",
                         {"element_type": "terminals", "element_id": f["terminal_id"], "field": "id"}, "warning") for f in faults if f["status"] == "no_source"]
    settings = {k: command.get(k) for k in ("lv_tolerance_percent", "lv_correction_c_max", "t_min_s", "duration_s")} if iec else None
    return {
        "schema_version": "1.0.0", "command_id": command["id"], "network_id": model["network_id"], "scenario_id": scenario_id,
        **{k: command[k] for k in ("method", "fault_type", "case")}, "voltage_pu": command.get("voltage_pu"),
        "iec_settings": settings, "factors": factors,
        "fault_r_ohm": command.get("fault_r_ohm", 0), "fault_x_ohm": command.get("fault_x_ohm", 0),
        "status": "partial" if any(f["status"] == "no_source" for f in faults) else "completed", "faults": faults,
        "equipment_checks": iec60909.rating_checks(model, command, faults) if iec else [],
        "assumptions": _assumptions(command, units) + _tolerance_text(network, command), "provenance": provenance(network, command, scenario_id, grid_ids),
    }, notes


def _tolerance_text(network, command):
    if not any(resolve(network, kind, row).get("impedance_tolerance_percent") for kind in ("transformers_2w", "transformers_3w") for row in network[kind]):
        return []
    return [f"Transformer impedances are at the {'lower' if command['case'] == 'max' else 'upper'} end of their tolerance, which gives the {'highest' if command['case'] == 'max' else 'lowest'} current"]
