"""Rotor circuits, regulator and stabiliser against printed eigenvalues and simulations (WP-3.31). Data stay in the private library."""
import math
import types

import numpy as np
import pytest
from private_fixtures import load_private_fixture
from qe_power.native.dynamics import _groups, _Motion, _State
from qe_power.native.dynamics.rotor import AT
from qe_power.native.dynamics.setup import machines_at_start
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.study import prepared, run_plant_study

KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")


def network(book, grid_pu, *branches):
    """One machine G, lines [(id, from, to, x)] and a stiff grid at N, everything on the rating of the machine."""
    names = sorted({end for _, a, b, _ in branches for end in (a, b)})
    place = {"grid_id": "g", "nominal_kv": book["kv"], "phase_technology": "ABC", "usage": "busbar"}
    model = {"schema_version": "1.1.0", "network_id": "book", "base_mva": book["base_mva"], "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": book["frequency_hz"]}],
             "terminals": [{"id": n, "name": n, **place} for n in names], **{k: [] for k in KINDS}}
    model["lines"] = [{"id": n, "name": n, "from": {"terminal": a}, "to": {"terminal": b}, "model": "direct", "length_km": 1, "r_pu": 0, "x_pu": x} for n, a, b, x in branches]
    model["external_grids"] = [{"id": "grid", "name": "grid", "bus": {"terminal": "N"}, "control": "slack", "v_setpoint_pu": grid_pu}]
    model["synchronous_machines"] = [{"id": "sg", "name": "sg", "bus": {"terminal": "G"}, "control": "voltage", "p_mw": book["p_mw"], "v_setpoint_pu": 1.0, "sn_mva": book["base_mva"], "vn_kv": book["kv"]}]
    return model


def parts(book, rotor, regulator, stabiliser):
    def one(row):
        return [row | {"machine_id": "sg"}] if row else []
    return {"machines": [{"machine_id": "sg", "inertia_h_s": book["inertia_h_s"], "xd_transient_pu": book["xd_transient_pu"], "damping_pu": 0}], "rotor_circuits": one(rotor), "regulators": one(regulator), "stabilisers": one(stabiliser)}


def eigenvalues(book, item):
    """Ours, with small changes of saturation kept apart in each axis, which is how the book linearises."""
    small = book["small_signal"]
    model = network(book, small["grid_pu"], ("L", "G", "N", small["reactance_pu"]))
    snapshot, _ = prepared(model, None)
    base = solve_nr(snapshot, Options(1e-9, 50))
    machines, loads = machines_at_start(model, snapshot, base.voltage, parts(book, book[item["rotor"]], item["regulator"], item["stabiliser"]))
    state = _State(snapshot, loads, machines)
    motion = _Motion(machines, state, state, _groups(snapshot, machines), 2 * math.pi * book["frequency_hz"], state, base.voltage)
    rotors, rest, at = motion.rotors, motion.unpack(motion.begin()), [state.at[j] for j in motion.full]
    source = (motion.size * np.exp(1j * motion.start))[motion.plain]
    id0, iq0, _, d0, q0, _ = rotors.currents(rest, state.v[np.ix_(at, motion.full)], state.v[np.ix_(at, motion.plain)] @ source)
    curve = book["saturation"]
    k = 1 / (1 + curve["a"] * curve["b"] * np.exp(curve["b"] * (np.hypot(d0, q0) - curve["threshold"])))
    sd, sq = 1 / (1 / (k * rotors.xad) + rotors.bfd + rotors.b1d), 1 / (1 / (k * rotors.xaq) + rotors.b1q + rotors.b2q)

    def inside(self, now, _):
        moved = now - rest
        return (d0 + sd * (id0 + moved[AT["field"]] * self.bfd + moved[AT["d1"]] * self.b1d), q0 + sq * (iq0 + moved[AT["q1"]] * self.b1q + moved[AT["q2"]] * self.b2q), self.xl + sd, self.xl + sq, sd, sq)
    rotors.inside, rotors.saturated = types.MethodType(inside, rotors), False
    return motion.modes()


def test_printed_eigenvalues():
    book = load_private_fixture("kundur-12-13.json")
    for item in book["small_signal"]["sets"]:
        ours = eigenvalues(book, item)
        for n, value in enumerate(item["values"]):
            miss = min(max(abs(e.real - value["re"]) / value["half_re"], abs(abs(e.imag) - value["im"]) / value["half_im"] if value["half_im"] else (0 if abs(e.imag) < 1e-6 else 99)) for e in ours)
            assert miss <= 1 + 1e-6, f"kundur {item['name']}: eigenvalue {n} misses by {miss:.2f} half digits"


@pytest.mark.parametrize("case", range(6))
def test_simulated_faults_end_as_printed(case):
    book = load_private_fixture("kundur-12-13.json")
    fault = book["fault"]
    clearing, regulator, stabiliser, outcome, swing = fault["cases"][case]
    model = network(book, fault["grid_pu"], ("T", "G", "HT", fault["transformer_pu"]), ("C1", "HT", "N", fault["circuits_pu"][0]), ("C2", "HT", "N", fault["circuits_pu"][1]))
    command = {"schema_version": "1.0.0", "study": "transient_stability", "id": "x", "fault_terminal_id": "HT", "fault_r_ohm": 0, "clearing_s": clearing, "opened_element_ids": ["C2"], "duration_s": 5, "find_critical_time": False,
               **parts(book, fault["rotor"], fault["regulator"] if regulator else None, fault["stabiliser"] if stabiliser else None)}
    result, problems = run_plant_study(model, command)
    assert result is not None, [p.message for p in problems]
    assert next(f["value"] for f in result["summary"] if f["label"] == "Outcome") == outcome, f"case {case}"
    if swing:
        series = next(c for c in result["charts"] if c["title"] == "Rotor angle")["series"][0]
        _, once = np.unique(series["x"], return_index=True)  # the moment of clearing is there twice
        angle = np.array(series["y"])[once]
        tops = np.sum((angle[1:-1] > angle[:-2]) & (angle[1:-1] >= angle[2:]))
        assert tops + 1 == swing, f"case {case}: lost in another swing"
