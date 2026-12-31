"""N-1 and grouped outages by full AC, optionally ranked first by DC (WP-3.15).

base = AC solution of the intact network; stop if it fails
for each outage:
    switch the elements off, compile again (islands may form)
    full AC, starting from the base voltages, then from flat if that fails
    list violations, unsupplied terminals and lost load
with DC screening: rank all outages by their worst DC loading, solve the top ac_count
"""
import math

import numpy as np
from qe_core.power import apply_scenario
from qe_core.studies import validate_study
from qe_core.studies.contingency import OUTAGE_KINDS, validate_contingency_command
from qe_core.validation import diagnostic

from qe_power.native.core import compile_model
from qe_power.native.guard import guarded
from qe_power.native.loadflow.dc import solve_dc
from qe_power.native.loadflow.register import options_from, provenance, solver_for
from qe_power.native.loadflow.report import present, violations, without_supply

from .screening import outage_flows


@guarded
def run_contingencies(network, command, scenario_id=None, grid_ids=None, progress=None):
    """Return (result, diagnostics); result is None when nothing could be run.

    progress(done, total, outage id) is called after every outage.
    """
    problems = validate_contingency_command(command) or validate_study(command["load_flow"], "command")
    if problems:
        return None, problems
    flow = command["load_flow"]
    options, refused = options_from(flow)
    if flow["method"] == "dc":
        refused.append(("method", "Contingency results are AC; use screening for the DC ranking"))
    if refused:
        return None, [diagnostic("UNSUPPORTED_OPTION", text, "command", flow["id"], field) for field, text in refused]
    model, problems = apply_scenario(network, scenario_id)
    problems = problems or validate_contingency_command(command, model)
    if problems:
        return None, problems
    outcome = compile_model(model, grid_ids)
    if not outcome.ok:
        return None, outcome.diagnostics
    study = _Study(model, command, grid_ids, options, solver_for(flow, options))
    result = {"schema_version": "1.0.0", "command_id": command["id"], "network_id": network["network_id"],
              "screening": command["screening"], "provenance": provenance(network, command, scenario_id, grid_ids)}
    base = study.solve(outcome.value)
    result["base_case"] = {"status": base["status"], "violations": base["violations"], "diagnostics": base["diagnostics"]}
    if not base["valid"]:
        return result | {"status": "base_case_failed", "contingencies": []}, outcome.diagnostics
    study.remember(outcome.value, base)
    # Load that is dead before any outage belongs to the base case; the outages only count what they add.
    lost = [{**v, "base_value": v["value"]} for v in without_supply(model, base["tables"])]
    result["base_case"]["violations"] = lost + base["violations"]
    outages = _outages(model, command, grid_ids)
    ranking = {}
    if command["screening"] == "dc_screen_then_ac":
        ranking, problems = _rank(study, outcome.value, outages)
        if problems:
            return None, problems
    chosen = set(sorted(ranking, key=lambda name: -ranking[name])[:command["ac_count"]]) if ranking else set(outages)
    rows = []
    for name, elements in outages.items():
        rows.append(study.contingency(name, elements, name in chosen, ranking.get(name)))
        if progress:
            progress(len(rows), len(outages), name)
    rows.sort(key=_severity)
    return result | {"status": "completed", "contingencies": rows}, outcome.diagnostics


def _severity(row):
    """Failures first, then lost load, then the worst excess over a limit; unevaluated last, by DC rank."""
    excess = max((v["value"] / v["limit"] if v["kind"] != "undervoltage" else v["limit"] / v["value"] for v in row["violations"]), default=0)
    unsolved = row["evaluation"] == "full_ac" and row["status"] not in ("converged", "partial")
    dc = row["dc_worst_loading_percent"] or 0
    return row["evaluation"] != "full_ac", not unsolved, -row["unsupplied_load_mw"], -excess, -(row["worst_loading_percent"] or 0), -dc, row["id"]


def _outages(model, command, grid_ids):
    grids = set(grid_ids) if grid_ids is not None else {g["id"] for g in model["grids"]}
    inside = {t["id"] for t in model["terminals"] if t["grid_id"] in grids}
    outages = {group["id"]: list(group["element_ids"]) for group in command["groups"]}
    for kind in command["n_minus_1"]:
        for row in model[kind]:
            touches = any(isinstance(end, dict) and end.get("terminal") in inside for end in row.values())
            if not row.get("out_of_service") and touches:
                # A group may already use the plain element id as its name.
                name = row["id"] if row["id"] not in outages else f"n-1:{row['id']}"
                outages[name] = [row["id"]]
    return outages


def _rank(study, snapshot, outages):
    """Worst DC loading per outage. Islanding outages rank first, since DC cannot judge them."""
    rated = [b for b in snapshot.branches if b.rated_ka[0]]
    if not rated:
        return None, [diagnostic("NO_RATINGS", "DC screening needs rated currents on at least one branch", "contingency", study.command["id"], "screening")]
    if any(solve_dc(snapshot).flows_mw[b.id] is None for b in snapshot.branches):
        return None, [diagnostic("DC_BASE_CASE", "The DC base case does not solve every branch", "contingency", study.command["id"], "screening")]
    ranking = {}
    quick = outage_flows(snapshot, [elements[0] for elements in outages.values() if len(elements) == 1])
    for name, elements in outages.items():
        flows = quick.get(elements[0]) if len(elements) == 1 else None
        if flows is None:
            outcome = study.without(elements)
            if not outcome.ok:
                ranking[name] = math.inf
                continue
            solved = solve_dc(outcome.value)
            flows = solved.flows_mw if solved.status == "solved" else None
        if flows is None:
            ranking[name] = math.inf
            continue
        ranking[name] = max((100 * abs(flows[b.id]) / (math.sqrt(3) * snapshot.nominal_kv[b.i] * b.rated_ka[0])
                             for b in rated if flows.get(b.id) is not None), default=0.0)
    return ranking, []


class _Study:
    def __init__(self, model, command, grid_ids, options, solver):
        self.model, self.command, self.grid_ids = model, command, grid_ids
        self.options, self.solver = options, solver
        monitored = command.get("monitored_element_ids")
        self.monitored = None if monitored is None else set(monitored)
        self.base_values, self.base_voltage = {}, {}

    def without(self, elements):
        gone = set(elements)
        changed = {kind: [{**row, "out_of_service": True} if row["id"] in gone else row for row in self.model[kind]] for kind in OUTAGE_KINDS}
        return compile_model({**self.model, **changed}, self.grid_ids)

    def solve(self, snapshot, start=None):
        solved = self.solver(snapshot, start)
        if not solved.valid and start is not None:
            solved = self.solver(snapshot, None)
        row = {"status": solved.status, "valid": solved.valid, "diagnostics": list(solved.diagnostics), "violations": [], "tables": None}
        if solved.valid:
            tables = present(snapshot, solved.voltage, solved.flows, self.options.load_voltage_dependency)
            found = violations(self.model, tables, self.command["limits"], self.monitored)
            row.update(tables=tables, voltage=solved.voltage,
                       violations=[{**v, "base_value": self.base_values.get((v["unit"], v["element_id"]))} for v in found])
        return row

    def remember(self, snapshot, base):
        self.base_values = {("percent", b["element_id"]): b["loading_percent"] for b in base["tables"]["branches"]}
        self.base_values |= {("pu", t["terminal_id"]): t["vm_pu"] for t in base["tables"]["terminals"]}
        self.base_voltage = {name: base["voltage"][i] for i, name in enumerate(snapshot.node_ids)}
        self.base_voltage |= {name: base["voltage"][i] for name, i in snapshot.terminal_to_node.items()}
        self.base_supplied = {t["terminal_id"] for t in base["tables"]["terminals"] if t["supplied"]}
        self.base_unsupplied_load = base["tables"]["totals"]["unsupplied_load_mw"]

    def contingency(self, name, elements, evaluate, rank):
        row = {"id": name, "element_ids": elements, "evaluation": "full_ac" if evaluate else "not_evaluated", "status": "not_evaluated",
               "dc_worst_loading_percent": None if rank is None or math.isinf(rank) else rank, "worst_loading_percent": None,
               "unsupplied_terminal_ids": [], "unsupplied_load_mw": 0.0, "violations": [], "diagnostics": []}
        if rank is not None and math.isinf(rank):
            row["diagnostics"].append("DC screening could not judge this outage because it splits the network")
        if not evaluate:
            return row
        outcome = self.without(elements)
        if not outcome.ok:
            return row | {"status": "invalid_network", "diagnostics": row["diagnostics"] + [d.message for d in outcome.diagnostics]}
        snapshot = outcome.value
        start = np.array([self.base_voltage.get(node, complex(np.nan, np.nan)) for node in snapshot.node_ids])
        solved = self.solve(snapshot, start)
        row.update(status=solved["status"], diagnostics=row["diagnostics"] + solved["diagnostics"], violations=solved["violations"])
        if solved["valid"]:
            tables = solved["tables"]
            loadings = [b["loading_percent"] for b in tables["branches"] if b["loading_percent"] is not None
                        and (self.monitored is None or b["element_id"] in self.monitored)]
            row["worst_loading_percent"] = max(loadings, default=None)
            row["unsupplied_terminal_ids"] = [t["terminal_id"] for t in tables["terminals"] if not t["supplied"] and t["terminal_id"] in self.base_supplied]
            row["unsupplied_load_mw"] = tables["totals"]["unsupplied_load_mw"] - self.base_unsupplied_load
        return row
