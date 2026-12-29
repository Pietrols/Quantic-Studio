"""Run every load flow method on every public case and compare with an independent reference (WP-3.2).

    uv run python tests/benchmarks/baseline.py            prints the table of docs/benchmarks/baseline-2026-12.md

Exit code 1 when a method leaves its tolerance. Times are of one machine and promise nothing.
"""
import argparse
import math
import platform
import sys
import tracemalloc
from dataclasses import dataclass
from importlib.metadata import version
from statistics import median

import numpy as np
from harness import compare, timed
from qe_power.adapters.pandapower.public_cases import CASES, load_reference
from qe_power.native.core import compile_model
from qe_power.native.loadflow.register import run_load_flow

METHODS = ("ac_newton_raphson", "ac_gauss_seidel", "ac_fast_decoupled_xb", "ac_fast_decoupled_bx", "dc")
# Fixed before the first run: PLAN.md WP-3.10 for Newton, WP-3.11 for the others, WP-3.17 for DC.
TOLERANCES = {
    "ac_newton_raphson": {"voltage_pu": 1e-8, "angle_degree": 1e-6, "p_mw": 1e-6, "q_mvar": 1e-6},
    "dc": {"voltage_pu": 1e-10, "angle_degree": 1e-8, "p_mw": 1e-7, "q_mvar": math.inf},
}
# Methods that converge slowly get room, so that the table shows how slowly.
BUDGET = {"ac_gauss_seidel": 20000, "ac_fast_decoupled_xb": 200, "ac_fast_decoupled_bx": 200}
OTHERS = {"voltage_pu": 1e-6, "angle_degree": 1e-4, "p_mw": 1e-2, "q_mvar": 1e-2}


@dataclass(frozen=True)
class Row:
    case: str
    method: str
    status: str
    iterations: int
    error: object
    cold_ms: float
    warm_ms: float

    @property
    def passed(self):
        return self.status == "converged" and self.error.passed


def two_nodes():
    """Our own reference: a line z = r + jx feeds S = P + jQ from 1 pu. With b = 1 - 2 (rP + xQ), V^2 = (b + sqrt(b^2 - 4 |z|^2 |S|^2)) / 2."""
    r, x, p, q = 0.02, 0.08, 0.6, 0.25
    b = 1 - 2 * (r * p + x * q)
    size = math.sqrt((b + math.sqrt(b * b - 4 * (r * r + x * x) * (p * p + q * q))) / 2)
    current = complex(p, -q) / size  # with the receiving voltage as reference
    source = size + complex(r, x) * current
    turn = -math.degrees(math.atan2(source.imag, source.real))
    kinds = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")
    place = {"grid_id": "g", "nominal_kv": 11, "phase_technology": "ABC", "usage": "busbar"}
    model = {"schema_version": "1.1.0", "network_id": "two-nodes", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
             "terminals": [{"id": "a", "name": "a", **place}, {"id": "b", "name": "b", **place}], **{k: [] for k in kinds}}
    model["external_grids"] = [{"id": "Q", "name": "Q", "bus": {"terminal": "a"}, "control": "slack", "v_setpoint_pu": 1}]
    model["lines"] = [{"id": "L", "name": "L", "from": {"terminal": "a"}, "to": {"terminal": "b"}, "model": "direct", "length_km": 1, "r_pu": r, "x_pu": x}]
    model["loads"] = [{"id": "D", "name": "D", "bus": {"terminal": "b"}, "model": "constant_power", "p_mw": 100 * p, "q_mvar": 100 * q}]
    return model, {"a": {"voltage_pu": 1.0, "angle_degree": 0.0}, "b": {"voltage_pu": size, "angle_degree": turn}}


def reference(case, dc):
    """(network, {id: quantities}) from pandapower at 1e-10 MVA, calculated now by its own code."""
    known = load_reference(case, dc)
    rows = {t["id"]: ({} if dc else {"voltage_pu": float(v)}) | {"angle_degree": float(a)} for t, v, a in zip(known.model["terminals"], known.vm_pu, known.va_degree, strict=True)}
    for name, flow in known.flows.items():
        rows[f"{name}:from"] = {"p_mw": flow["from_mw"], **({} if dc else {"q_mvar": flow["from_mvar"]})}
        if not dc:  # without losses the other end adds nothing
            rows[f"{name}:to"] = {"p_mw": flow["to_mw"], "q_mvar": flow["to_mvar"]}
    return known.model, rows


def solved(result):
    rows = {t["terminal_id"]: {"voltage_pu": t["vm_pu"], "angle_degree": t["va_degree"]} for t in result["terminals"]}
    for branch in result["branches"]:
        if not branch["sides"]:
            rows[f"{branch['element_id']}:from"] = {"p_mw": branch["p_mw"]}
        for name, side in zip(("from", "to"), branch["sides"], strict=False):
            rows[f"{branch['element_id']}:{name}"] = {"p_mw": side["p_mw"], "q_mvar": side["q_mvar"]}
    return rows


def command(method):
    return {"schema_version": "1.0.0", "id": "baseline", "method": method, "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off", "automatic_shunt_adjustment": False,
            "load_voltage_dependency": False, "distributed_slack": "none", "tolerance_mva": 1e-7, **({"max_iterations_inner": BUDGET[method]} if method in BUDGET else {})}


def run(case, method, repetitions=3, shift=0.0):
    """One row. shift moves the reference, to show that the harness notices."""
    if case == "two-nodes":
        network, expected = two_nodes()
    else:
        network, expected = reference(case, method == "dc")
    if shift:
        first = next(iter(expected))
        expected[first] = expected[first] | {"voltage_pu": expected[first]["voltage_pu"] + shift}
    results, samples = timed(lambda: run_load_flow(network, command(method))[0], repetitions)
    result = results[-1]
    if result is None or not result["valid"]:
        return Row(case, method, result["status"] if result else "refused", 0, None, 1000 * samples[0], 1000 * median(samples))
    actual = solved(result)
    error = compare({k: actual[k] for k in expected}, expected, TOLERANCES.get(method, OTHERS))
    return Row(case, method, result["status"], result["iterations"], error, 1000 * samples[0], 1000 * median(samples[1:] or samples))


def table(rows):
    lines = ["| Case | Method | Status | Iterations | Voltage, pu | Angle, deg | P, MW | Q, Mvar | First run, ms | Next runs, ms |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        errors = ["", "", "", ""] if r.error is None else ["" if r.method == "dc" else f"{r.error.voltage_pu:.0e}", f"{r.error.angle_degree:.0e}", f"{r.error.p_mw:.0e}" if r.case != "two-nodes" else "", "" if r.method == "dc" or r.case == "two-nodes" else f"{r.error.q_mvar:.0e}"]
        lines.append(f"| {r.case} | {r.method.removeprefix('ac_').replace('_', ' ')} | {r.status} | {r.iterations} | {' | '.join(errors)} | {r.cold_ms:.0f} | {r.warm_ms:.0f} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repetitions", type=int, default=5)
    count = parser.parse_args().repetitions
    rows = [run(case, method, count) for case in ("two-nodes", *CASES) for method in METHODS if not (case == "two-nodes" and method == "dc")]
    print(table(rows))
    model = load_reference("case118").model
    _, compiling = timed(lambda: compile_model(model), count)
    tracemalloc.start()
    run_load_flow(model, command("ac_newton_raphson"))
    peak = tracemalloc.get_traced_memory()[1]
    print(f"\ncase118: reading the network into arrays {1000 * median(compiling):.0f} ms; peak memory of a Newton run {peak / 1e6:.1f} MB (Python and NumPy objects)")
    print("Machine: " + ", ".join([platform.machine(), platform.system(), f"Python {platform.python_version()}", *(f"{name} {version(name)}" for name in ("numpy", "scipy", "pandapower", "qe-power"))]))
    return 0 if all(r.passed for r in rows) else 1


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
