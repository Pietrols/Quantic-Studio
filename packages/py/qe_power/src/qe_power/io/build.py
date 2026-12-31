"""What both importers share: the network being built, and the report of everything that changes on the way (WP-3.41).

The imported network has the admittances, powers and setpoints of the file. Whatever network v1 cannot hold is left out and
named. Nothing is changed silently.
"""
import math

import numpy as np
from qe_core.power import validate_network_v1
from qe_core.validation import Diagnostic, Outcome, diagnostic

LISTS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")
LARGEST = 20_000_000  # characters of a file


class ImportProblem(ValueError):
    """The file cannot be read; the message names the line."""


def whole_number(value, what):
    """A number that counts or names something. Files can hold 1e400, NaN and 1.5 there."""
    if not math.isfinite(value) or value != int(value):
        raise ImportProblem(f"{what} should be a whole number, not {value}")
    return int(value)


def refuse(message):
    return Outcome(diagnostics=[diagnostic("IMPORT_FAILED", message, "file", "file", "content")])


class Builder:
    def __init__(self, name, base_mva, frequency_hz):
        if not base_mva > 0:
            raise ImportProblem("The base power must be positive")
        self.base = float(base_mva)
        self.model = {"schema_version": "1.1.0", "network_id": name, "base_mva": self.base, "types": {},
                      "grids": [{"id": "grid", "name": "Imported grid", "frequency_hz": frequency_hz}], "terminals": [], **{k: [] for k in LISTS}}
        self.kv, self.used, self.notes, self.solution, self.negative = {}, set(), {}, {}, []

    def note(self, code, text, element=None):
        """Equal remarks are gathered, so a thousand lines without a rating give one message."""
        self.notes.setdefault((code, text), []).append(element)

    def fresh(self, identifier):
        name, k = identifier, 2
        while name in self.used:
            name, k = f"{identifier}-{k}", k + 1
        self.used.add(name)
        return name

    def terminal(self, number, name, kv, vm, va, low, high, off):
        if number in self.kv:
            raise ImportProblem(f"Bus {number} appears twice")
        identifier = self.fresh(f"bus-{number}")
        if not kv > 0:
            self.note("ASSUMED", "No base voltage in the file, 1 kV is used. Per-unit results are right, kV and kA are not", identifier)
            kv = 1.0
        self.kv[number] = float(kv)
        row = {"id": identifier, "name": name or f"Bus {number}", "grid_id": "grid", "nominal_kv": float(kv), "phase_technology": "ABC", "usage": "busbar"}
        if 0 < low < high:
            row |= {"v_min_pu": float(low), "v_max_pu": float(high)}
        if off:
            row["out_of_service"] = True
        elif vm > 0:
            row |= {"initial_vm_pu": float(vm), "initial_va_degree": float(va)}
            self.solution[identifier] = (float(vm), float(va))
        self.model["terminals"].append(row)

    def at(self, number, what):
        if number not in self.kv:
            raise ImportProblem(f"{what} is connected to bus {number}, which is not in the bus data")
        return {"terminal": f"bus-{number}"}

    def add(self, group, identifier, /, name=None, off=False, **fields):
        identifier = self.fresh(identifier)
        self.model[group].append({"id": identifier, "name": name or identifier, **({"out_of_service": True} if off else {}), **fields})
        return self.model[group][-1]

    def load(self, identifier, number, model, p, q, off=False):
        """Network v1 has no negative load. Fixed negative demand is a converter with fixed power, a negative admittance a shunt."""
        if not (p or q):
            return
        bus = self.at(number, "A load")
        if p >= 0:
            self.add("loads", identifier, off=off, bus=bus, model=model, p_mw=float(p), q_mvar=float(q))
        elif model == "constant_impedance":
            self.shunt(identifier, number, p, -q, off)
        else:
            self.add("static_generators", identifier.replace("load", "infeed", 1), off=off, bus=bus, control="pq", p_mw=-float(p), q_mvar=-float(q))
            if model == "constant_power":
                self.note("SIMPLIFIED", "A load with negative power became a converter with fixed power, which is electrically the same", identifier)
            else:
                self.note("SIMPLIFIED", "A negative load of constant current became a fixed power", identifier)

    def shunt(self, identifier, number, g_mw, b_mvar, off=False, **more):
        """b_mvar is injected at 1 pu, as both formats define it; network v1 counts consumption."""
        if g_mw or b_mvar:
            self.add("shunts", identifier, off=off, bus=self.at(number, identifier), p_mw=float(g_mw), q_mvar=-float(b_mvar), **more)

    def branch(self, name, i, j, z, charge, ratio, shift, rate, off, circuit="1", transformer=False, changer=None):
        """One series branch: impedance z on the J side, ideal ratio at I. Becomes a switch, a line or a transformer."""
        ends = self.at(i, name), self.at(j, name)
        if i == j:
            raise ImportProblem(f"{name} connects bus {i} to itself")
        if z.real < 0:
            self.negative.append(name)
            return
        vi, vj = self.kv[i], self.kv[j]
        if not transformer and vi == vj:
            if z == 0:
                self.add("switches", name, off=off, **{"from": ends[0], "to": ends[1]}, kind="coupler", closed=True)
                self.note("SIMPLIFIED", "A branch without impedance became a closed switch, so it shows no current", name)
                self._charging(name, i, j, charge, 1.0, off)
                return
            if charge < 0:
                self._charging(name, i, j, charge, 1.0, off)
                self.note("SIMPLIFIED", "Negative charging of a line became a shunt at each end, which is electrically the same", name)
                charge = 0
            row = self.add("lines", name, off=off, **{"from": ends[0], "to": ends[1]}, model="direct", length_km=1.0, r_pu=z.real, x_pu=z.imag)
            if charge:
                row["b_pu"] = float(charge)
            if rate > 0:
                row["max_current_ka"] = rate / (math.sqrt(3) * vi)
            else:
                self.note("ASSUMED", "No rating in the file, so there is no loading", row["id"])
            return
        if not transformer:
            self.note("SIMPLIFIED", "A line between two base voltages became a transformer with the ratio of these voltages", name)
        if z == 0:
            raise ImportProblem(f"{name}: a transformer needs an impedance")
        self._charging(name, i, j, charge, ratio, off)
        if rate <= 0:
            self.note("ASSUMED", f"No rating in the file, {self.base:g} MVA is used. Its loading means nothing until you enter the rated power", name)
        sn, side, more = rate if rate > 0 else self.base, "hv", {}
        if vj > vi:  # network v1 calls the higher voltage HV; seen from the other side the impedance is z a^2
            ends, vi, vj, side = ends[::-1], vj, vi, "lv"
            z, ratio, shift = z * ratio ** 2, 1 / ratio, -shift
        z = z * sn / self.base
        if changer:
            more = changer | {"tap_side": side}
        self.add("transformers_2w", name, off=off, hv=ends[0], lv=ends[1], model="direct", sn_mva=float(sn), vn_hv_kv=vi, vn_lv_kv=vj, r_pu=z.real, x_pu=z.imag, tap_ratio=float(ratio), phase_shift_degree=float(shift), **more)

    def _charging(self, name, i, j, charge, ratio, off):
        """Network v1 has no charging at transformers: half of it at each end, behind the ratio at I."""
        if charge:
            self.shunt(f"{name}-charging-i", i, 0, charge / 2 / ratio ** 2 * self.base, off)
            self.shunt(f"{name}-charging-j", j, 0, charge / 2 * self.base, off)

    def machines(self, number, kind, rows):
        """All machines of one bus. kind: 'slack', 'voltage' or 'pq'. rows: dict(name, p, q, low, high, p_low, p_high, v, sn, off, remote)."""
        first = next((r for r in rows if not r["off"]), None)
        leader = max((r for r in rows if not r["off"]), key=lambda r: r["p_high"], default=None)
        for r in rows:
            control = "pq" if kind == "pq" or (kind == "voltage" and not r["low"] < r["high"]) else "voltage"
            if kind == "slack" and r is leader:
                control = "slack"
            fields = {"bus": self.at(number, r["name"]), "control": control, "p_mw": float(r["p"])}
            if control == "pq":
                fields["q_mvar"] = float(r["q"])
                if kind == "voltage" and not r["off"]:
                    self.note("SIMPLIFIED", "Its reactive limits leave no room, so it keeps its reactive power instead of the voltage", r["name"])
            else:
                v = first["v"] if not r["off"] else r["v"]
                if v != r["v"]:
                    self.note("SIMPLIFIED", f"Machines on one bus ask for different voltages; that of {first['name']} is used", r["name"])
                fields["v_setpoint_pu"] = float(v)
                if control == "slack":
                    fields["va_setpoint_degree"] = self.solution.get(f"bus-{number}", (1, 0))[1]
                elif r.get("remote"):
                    fields["controlled_terminal"] = self.at(r["remote"], r["name"])["terminal"]
            for field, value in (("q_min_mvar", r["low"]), ("q_max_mvar", r["high"]), ("p_min_mw", r["p_low"]), ("p_max_mw", r["p_high"])):
                if math.isfinite(value) and abs(value) < 9998:  # both formats use 9999 for no limit
                    fields[field] = float(value)
            if r["sn"] > 0:
                fields["sn_mva"] = float(r["sn"])
            self.add("synchronous_machines", r["name"], off=r["off"], vn_kv=self.kv[number], **fields)

    def finish(self):
        """The validated network and the report. An invalid network is never returned."""
        if self.negative:
            shown = ", ".join(self.negative[:5]) + (f" and {len(self.negative) - 5} more" if len(self.negative) > 5 else "")
            raise ImportProblem(f"{len(self.negative)} branches have a negative resistance ({shown}). They come from a network reduction, and a network here cannot hold them")
        self._share_remote_control()
        problems = validate_network_v1(self.model)
        if problems:
            return Outcome(diagnostics=[diagnostic("IMPORT_FAILED", "The file gives an impossible network", "file", "file", "content"), *problems[:20]])
        report = []
        for (code, text), names in self.notes.items():
            known = [n for n in names if n]
            shown = ", ".join(known[:5]) + (f" and {len(known) - 5} more" if len(known) > 5 else "")
            report.append(Diagnostic(code, f"{text}{': ' if shown else ''}{shown}", {"element_type": "file", "element_id": known[0] if known else "file", "field": "content"}, "warning"))
        return Outcome(value=self.model, diagnostics=report + self._against_the_file())

    def _share_remote_control(self):
        """One node may hold a remote voltage. Where several do, or a machine there does, each holds its own bus at the voltage of the file."""
        control = {}
        for row in self.model["synchronous_machines"]:
            if row["control"] != "pq" and not row.get("out_of_service"):
                control.setdefault(row.get("controlled_terminal") or row["bus"]["terminal"], []).append(row)
        for target, rows in control.items():
            remote = [r for r in rows if r["bus"]["terminal"] != target]
            if remote and len({r["bus"]["terminal"] for r in rows}) > 1:
                for r in remote:
                    del r["controlled_terminal"]
                    r["v_setpoint_pu"] = self.solution.get(r["bus"]["terminal"], (r["v_setpoint_pu"],))[0]
                    self.note("SIMPLIFIED", "Several plants share the voltage of one bus. Each holds its own bus at the voltage of the file instead", r["id"])

    def _against_the_file(self):
        """Most files hold a solved case. Put its voltages into the imported network: if the power balances at every bus, the import is right.

        This needs no load flow, so it says nothing about convergence and is not blurred by limits or controls.
        """
        from qe_power.native.core import build_ybus, compile_model
        from qe_power.native.loadflow.loads import Demand

        prepared = compile_model(self.model)
        if prepared.value is None:
            return [_info("SOLUTION", "The load flow does not accept the network yet: " + prepared.diagnostics[0].message)]
        if len(set(self.solution.values())) < 2:
            return [_info("SOLUTION", "The file holds no solved voltages, so there is nothing to check the import with")]
        shot = prepared.value
        v, known = np.ones(len(shot.node_ids), dtype=complex), np.zeros(len(shot.node_ids), dtype=bool)
        for t, (size, angle) in self.solution.items():
            if t in shot.terminal_to_node:
                v[shot.terminal_to_node[t]], known[shot.terminal_to_node[t]] = size * np.exp(1j * np.radians(angle)), True
        y = build_ybus(shot).tocsr()
        stars = np.flatnonzero(~known)  # inner nodes of three-winding transformers carry no load, so their voltage follows
        if len(stars):
            v[stars] = 0
            v[stars] = -(y[stars] @ v) / y.diagonal()[stars]
        p, q = Demand(shot).specified(np.abs(v))
        s = v * np.conj(y @ v)
        kinds = np.array(shot.kinds)
        missing = np.where(kinds == "slack", 0, np.abs(s.real - p)) * self.base
        reactive = np.where(kinds == "pq", np.abs(s.imag - q), 0) * self.base
        worst, bad = int(np.argmax(missing)), int(np.argmax(reactive))
        # Neither format keeps more digits than this, and a load flow stops at some tolerance too.
        good = max(missing[worst], reactive[bad]) <= 1e-2 * self.base
        size = f"{missing[worst]:.3f} MW at {shot.node_ids[worst]} and {reactive[bad]:.3f} Mvar at {shot.node_ids[bad]}"
        text = (f"The voltages in the file fit the imported network: the largest error of the power balance is {size}" if good else
                f"The voltages in the file do not balance the power: {size} are missing. Either the file holds a case that is not solved, or something that is not imported carries this power")
        return [_info("SOLUTION", text)]


def _info(code, message):
    return Diagnostic(code, message, {"element_type": "file", "element_id": "file", "field": "content"}, "info")
