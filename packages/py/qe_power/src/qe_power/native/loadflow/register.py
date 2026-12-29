"""Run a contract load flow command on a network v1 model (WP-3.18).

Every method the command can name is either solved here or refused by name;
there is no silent fallback to another method or engine.
"""
from importlib.metadata import version

import numpy as np
from qe_core.power import apply_scenario
from qe_core.studies import canonical_input_hash, validate_study
from qe_core.validation import diagnostic

from qe_power.native.core import compile_model

from .dc import solve_dc
from .fast_decoupled import solve_fd
from .gauss_seidel import solve_gs
from .newton import solve_nr
from .options import Options
from .report import CONVENTION, present, violations

ENGINE = "qe_power.native"
DEFAULT_LIMITS = {"loading_percent": 100.0, "v_min_pu": 0.95, "v_max_pu": 1.05}
# Contract defaults (load-flow-command schema). Gauss-Seidel needs its own budget, PLAN.md WP-3.11.
INNER = {"ac_gauss_seidel": 2000}


def options_from(command):
    """Options for the command, and what it asks for that the engine cannot do."""
    refused = []
    if command["method"] == "ac_newton_raphson_current":
        refused.append(("method", "The current-injection formulation is not built yet"))
    if command["initialization"] != "flat_start":
        refused.append(("initialization", "Starting from a previous result is not connected yet"))
    if command["automatic_shunt_adjustment"]:
        refused.append(("automatic_shunt_adjustment", "Network v1 has no switched shunt steps yet"))
    options = Options(
        command.get("tolerance_mva", 1e-3), command.get("max_iterations_inner", INNER.get(command["method"], 25)),
        command.get("nr_max_voltage_step_pu"), command["consider_q_limits"], command.get("max_iterations_outer", 20),
        command["load_voltage_dependency"], command["automatic_tap_adjustment"], command["distributed_slack"])
    if options.problem():
        refused.append(("options", options.problem()))
    return options, refused


def solver_for(command, options):
    method = command["method"]
    if method == "ac_gauss_seidel":
        return lambda s, start=None: solve_gs(s, options, command.get("gs_acceleration", 1.47), start)
    if method.startswith("ac_fast_decoupled"):
        caps = command.get("fd_angle_cap_rad", 0.4), command.get("fd_voltage_cap_pu", 0.3)
        return lambda s, start=None: solve_fd(s, options, method[-2:].upper(), *caps, start)
    return lambda s, start=None: solve_nr(s, options, start)


def provenance(*inputs):
    return {"engine": ENGINE, "engine_version": version("qe-power"), "input_hash_sha256": canonical_input_hash(inputs)}


def run_load_flow(network, command, scenario_id=None, grid_ids=None, limits=None):
    """Return (result, diagnostics). result is None when the input cannot be solved at all."""
    problems = validate_study(command, "command")
    if problems:
        return None, problems
    options, refused = options_from(command)
    if refused:
        return None, [diagnostic("UNSUPPORTED_OPTION", text, "command", command["id"], field) for field, text in refused]
    model, problems = apply_scenario(network, scenario_id)
    if problems:
        return None, problems
    outcome = compile_model(model, grid_ids)
    if not outcome.ok:
        return None, outcome.diagnostics
    snapshot, limits = outcome.value, limits or DEFAULT_LIMITS
    result = {"network_id": network["network_id"], "command_id": command["id"], "scenario_id": scenario_id,
              "method": command["method"], "sign_convention": CONVENTION, "limits": limits,
              "excluded_element_ids": list(snapshot.excluded),
              "provenance": provenance(network, command, scenario_id, grid_ids, limits)}
    if command["method"] == "dc":
        return result | _dc_tables(snapshot), outcome.diagnostics
    solved = solver_for(command, options)(snapshot)
    result |= {"status": solved.status, "valid": solved.valid, "iterations": solved.iterations, "messages": list(solved.diagnostics),
               "controls": solved.state, "trace": solved.trace, "terminals": [], "branches": [], "sources": [], "totals": None,
               "violations": []}
    if solved.valid:
        result |= present(snapshot, solved.voltage, solved.flows, options.load_voltage_dependency)
        result["violations"] = violations(model, result, limits)
    return result, outcome.diagnostics


def _dc_tables(snapshot):
    """DC results are angles and active power only; voltage magnitude and losses are not claimed."""
    solved = solve_dc(snapshot)
    degrees = {name: None if angle is None else float(np.rad2deg(angle)) for name, angle in solved.angles_rad.items()}
    return {"status": {"solved": "converged"}.get(solved.status, solved.status), "valid": solved.status in ("solved", "partial"),
            "iterations": 1, "messages": list(solved.diagnostics), "controls": {}, "trace": [solved.trace], "sources": [],
            "totals": None, "violations": [],
            "terminals": [{"terminal_id": name, "supplied": degrees[snapshot.node_ids[i]] is not None, "vm_pu": None, "vm_kv": None,
                           "va_degree": degrees[snapshot.node_ids[i]]} for name, i in snapshot.terminal_to_node.items()],
            "branches": [{"element_id": b.id, "kind": b.kind, "sides": [], "p_mw": solved.flows_mw[b.id], "loss_mw": None,
                          "loading_percent": None} for b in snapshot.branches]}
