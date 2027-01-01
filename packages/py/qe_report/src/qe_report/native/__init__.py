"""Markdown reports for the native power engines (WP-3.43)."""

def _n(value, digits=3):
    return "-" if value is None else f"{value:.{digits}f}"


def _table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(row) + " |" for row in rows), ""]


def _violation(row):
    digits, unit = {"percent": (1, " %"), "pu": (4, " pu"), "MW": (3, " MW")}[row["unit"]]
    cells = [row["kind"], row["element_id"], _n(row["value"], digits) + unit, _n(row["limit"], digits) + unit]
    return cells + [_n(row["base_value"], digits)] if "base_value" in row else cells


def _provenance(result):
    source = result["provenance"]
    return ["## Provenance", "", f"- Engine: {source['engine']} {source['engine_version']}", f"- Input SHA-256: {source['input_hash_sha256']}", ""]


def render_native_loadflow(result, diagnostics=(), title="Load flow report"):
    lines = [f"# {title}", "", f"Network: {result['network_id']}", f"Method: {result['method']}",
             f"Scenario: {result['scenario_id'] or 'base data'}", f"Status: **{result['status']}** in {result['iterations']} iterations",
             f"Sign convention: {result['sign_convention']}", ""]
    notes = [d["message"] for d in diagnostics] + list(result["messages"])
    lines += ["## Messages", "", *([f"- {text}" for text in notes] or ["No messages."]), ""]
    if not result["valid"]:
        return "\n".join(lines + ["No solution is reported, because the study did not converge.", "", *_provenance(result)])
    if result["totals"]:
        t = result["totals"]
        lines += ["## Power balance", "", "Generation = load + shunts + losses + residual", "",
                  f"{_n(t['generation_mw'])} = {_n(t['load_mw'])} + {_n(t['shunt_mw'])} + {_n(t['losses_mw'])} + ({t['balance_residual_mw']:.2e}) MW", ""]
        if t["unsupplied_load_mw"]:
            lines += [f"Load without supply: {_n(t['unsupplied_load_mw'])} MW", ""]
    lines += ["## Limits exceeded", ""]
    limits = result["limits"]
    lines += _table(["Check", "Element", "Value", "Limit"], map(_violation, result["violations"])) if result["violations"] else \
        [f"None. Loading limit {_n(limits['loading_percent'], 0)} %, voltage {limits['v_min_pu']} to {limits['v_max_pu']} pu unless a terminal has its own.", ""]
    state = result["controls"]
    if any(state.values()):
        lines += ["## Controls", ""]
        lines += [f"- {name}: tap {position:.6g}" for name, position in state.get("tap_positions", {}).items()]
        lines += [f"- {name}: {steps} steps on" for name, steps in state.get("shunt_steps", {}).items()]
        lines += [f"- {name}: machines held at Q{side}" for name, side in state.get("at_reactive_limit", {}).items()] + [""]
    lines += ["## Terminals", "", *_table(["Terminal", "V (pu)", "V (kV)", "Angle (deg)"], (
        [t["terminal_id"], _n(t["vm_pu"], 4), _n(t["vm_kv"]), _n(t["va_degree"])] if t["supplied"] else [t["terminal_id"], "no supply", "-", "-"]
        for t in result["terminals"]))]
    if result["method"] == "dc":
        lines += ["## Branches (active power only)", "", *_table(["Element", "P (MW)"], ([b["element_id"], _n(b["p_mw"])] for b in result["branches"]))]
    else:
        lines += ["## Branches", "", *_table(["Element", "Side", "Terminal", "P (MW)", "Q (Mvar)", "I (kA)", "Loading (%)"], (
            [b["element_id"], s["side"], s["terminal_id"], _n(s["p_mw"]), _n(s["q_mvar"]), _n(s["i_ka"], 4), _n(s["loading_percent"], 1)]
            for b in result["branches"] for s in b["sides"]))]
        lines += ["## Sources", "", *_table(["Node", "Control", "P (MW)", "Q (Mvar)", "Qmin", "Qmax"], (
            [s["node_id"], s["control"], _n(s["p_mw"]), _n(s["q_mvar"]), _n(s["q_min_mvar"]), _n(s["q_max_mvar"])] for s in result["sources"]))]
        lines += ["## Working", "", "Mismatch = specified power - calculated power, S = V conj(Y V). Iteration stops when the largest value times the base is within the tolerance.", "",
                  *_table(["Outer", "Iteration", "Largest mismatch (pu)", "At node", "Control action"], (
                      [str(e.get("outer", 0)), str(e["iteration"]), f"{e['max_mismatch_pu']:.3e}", str(e.get("worst_node") or "-"), "; ".join(e.get("control_actions", [])) or "-"]
                      for e in _shorten(result["trace"])))]
    return "\n".join(lines + _provenance(result))


def _shorten(trace, keep=30):
    """Long Gauss-Seidel histories keep their first and last rows; results.json has them all."""
    return trace if len(trace) <= keep else [*trace[:keep // 2], *trace[-keep // 2:]]


def render_contingency(result, diagnostics=()):
    rows = result["contingencies"]
    solved = [r for r in rows if r["evaluation"] == "full_ac"]
    base = result["base_case"]
    lines = ["# Contingency report", "", f"Network: {result['network_id']}", f"Status: **{result['status']}**",
             f"Screening: {result['screening']}", f"Outages: {len(rows)}, solved with AC: {len(solved)}, not evaluated: {len(rows) - len(solved)}", "",
             "## Messages", "", *([f"- {t}" for t in [d["message"] for d in diagnostics] + base["diagnostics"]] or ["No messages."]), "",
             "## Base case", "", f"Status: {base['status']}", ""]
    head = ["Check", "Element", "Value", "Limit", "Base value"]
    lines += _table(head, map(_violation, base["violations"])) if base["violations"] else ["No limits exceeded.", ""]
    lines += ["## Outages, most severe first", "", *_table(
        ["Outage", "Result", "Worst loading (%)", "Limits exceeded", "Lost load (MW)", "DC loading (%)"], (
            [r["id"], r["status"] if r["evaluation"] == "full_ac" else "not evaluated", _n(r["worst_loading_percent"], 1), str(len(r["violations"])) if r["evaluation"] == "full_ac" else "-",
             _n(r["unsupplied_load_mw"], 2) if r["evaluation"] == "full_ac" else "-", _n(r["dc_worst_loading_percent"], 1)] for r in rows))]
    if len(solved) < len(rows):
        lines += ["Outages marked not evaluated were ranked by DC only. DC ignores reactive power and voltage, so they are not shown to be safe.", ""]
    for r in solved:
        if r["violations"] or r["unsupplied_terminal_ids"] or r["status"] != "converged":
            lines += [f"### {r['id']}", ""]
            lines += _table(head, map(_violation, r["violations"])) if r["violations"] else []
            if r["unsupplied_terminal_ids"]:
                lines += ["Without supply: " + ", ".join(r["unsupplied_terminal_ids"]), ""]
            if r["status"] not in ("converged", "partial"):
                lines += [*(f"- {t}" for t in r["diagnostics"]), ""]
    return "\n".join(lines + _provenance(result))


FAULTS = {"three_phase": "Three-phase", "phase_to_phase": "Phase-to-phase", "phase_to_earth": "Phase-to-earth",
          "two_phase_to_earth": "Two-phase-to-earth"}


def _ohm(z):
    return "-" if z is None else f"{z['r_ohm']:.4f} {'-' if z['x_ohm'] < 0 else '+'} j{abs(z['x_ohm']):.4f}"



def _fault_voltage(result):
    if result["method"] != "iec60909":
        return f"Voltage before the fault: {result['voltage_pu']} pu"
    s = result["iec_settings"]
    return f"IEC 60909: low-voltage tolerance {s['lv_tolerance_percent']} %, minimum time delay {s['t_min_s']} s, duration {s['duration_s']} s"


def _iec_duties(solved):
    rows = [f for f in solved if f["iec"]]
    if not rows:
        return []
    lines = ["## Currents for equipment selection (IEC 60909)", "", *_table(
        ["Terminal", "c", "Ik'' (kA)", "R/X", "kappa", "ip (kA)", "Ib (kA)", "Ik (kA)", "m", "n", "Ith (kA)", "Near generator or motors"], (
            [f["terminal_id"], _n(f["iec"]["c"], 2), _n(f["ik_ka"]), _n(f["iec"]["rx_ratio"], 4), _n(f["iec"]["kappa"]), _n(f["iec"]["ip_ka"]), _n(f["iec"]["ib_ka"]),
             _n(f["iec"]["ik_steady_ka"]), _n(f["iec"]["m"]), _n(f["iec"]["n"], 1), _n(f["iec"]["ith_ka"]), "yes" if f["iec"]["near_generator"] else "no"] for f in rows)),
        "ip = kappa sqrt(2) Ik'', Ith = Ik'' sqrt(m + n). A dash means not available, never zero:", ""]
    missing = {(f["terminal_id"], u["reason"]) for f in rows for u in f["iec"]["unavailable"]}
    return lines + ([f"- {place}: {reason}" for place, reason in sorted(missing)] or ["- nothing is missing"]) + [""]


CHECKS = {"making": "Making, peak", "breaking": "Breaking", "short_time": "Short-time"}


def _rating_checks(checks):
    if not checks:
        return []
    return ["## Switch ratings", "", *_table(["Switch", "At terminal", "Check", "Duty (kA)", "Allowed (kA)", "Used (%)", "Verdict", "Basis"], (
        [c["element_id"], c["terminal_id"], CHECKS[c["check"]], _n(c["duty_ka"]), _n(c["rating_ka"]), _n(c["used_percent"], 1), "sufficient" if c["sufficient"] else "**too small**", c["note"]] for c in checks)),
        "Each switch is judged by the whole current of its busbar. The current through one switch can be smaller.", ""]


def _factors(factors):
    if not factors:
        return []
    return ["Impedances multiplied before the calculation:", "", *_table(["Element", "Factor", "Value"], ([f["element_id"], f["factor"], _n(f["value"], 4)] for f in factors))]


def render_short_circuit(result, diagnostics=()):
    faults, earth = result["faults"], "earth" in result["fault_type"]
    solved = [f for f in faults if f["status"] == "solved"]
    lines = ["# Short-circuit report", "", f"Network: {result['network_id']}", f"Scenario: {result['scenario_id'] or 'base data'}",
             f"Fault: {FAULTS[result['fault_type']].lower()}, {result['case']}imum current",
             _fault_voltage(result), f"Fault impedance: {result['fault_r_ohm']} + j{result['fault_x_ohm']} ohm", "",
             "**Classical method, not an IEC 60909 study.** Do not select equipment from peak or thermal current: they are not calculated." if result["method"] != "iec60909" else
             "**IEC 60909 method, factors from textbooks.** The standard itself was not used, so have the result checked before it carries a safety decision.", "",
             "## Messages", "", *([f"- {d['message']}" for d in diagnostics] or ["No messages."]), "",
             "## Assumptions", "", *(f"- {text}" for text in result["assumptions"]), "", "## Fault currents", ""]
    head = ["Terminal", "U (kV)", "Ik (kA)", *(["3 I0 (kA)"] if earth else ["Sk (MVA)"] if result["fault_type"] == "three_phase" else []), "Z1 (ohm)"]
    if result["fault_type"] != "three_phase":
        head += ["Z2 (ohm)"]
    if earth:
        head += ["Z0 (ohm)"]
    rows = []
    for f in faults:
        cells = [f["terminal_id"], _n(f["nominal_kv"], 2), _n(f["ik_ka"]) if f["status"] == "solved" else "no source"]
        cells += [_n(f["ik_earth_ka"], 4)] if earth else [_n(f["sk_mva"], 1)] if result["fault_type"] == "three_phase" else []
        cells += [_ohm(f["z1"])] + ([_ohm(f["z2"])] if result["fault_type"] != "three_phase" else [])
        if earth:
            cells += [_ohm(f["z0"]) if f["z0"] or f["status"] != "solved" else "no path"]
        rows.append(cells)
    lines += _table(head, rows)
    lines += _iec_duties(solved) + _rating_checks(result.get("equipment_checks"))
    if solved:
        lines += ["## Working", "", solved[0]["working"]["equation"], ""]
        lines += _factors(result["factors"])
        lines += _table(["Terminal", "V (pu)", "Base (kA)", "I1 (pu)", "I1 (kA)"], (
            [f["terminal_id"], _n(f["working"]["voltage_pu"], 4), _n(f["working"]["base_ka"], 4), _n(f["working"]["i1_pu"], 4),
             _n(f["sequence_currents"]["i1"]["magnitude"], 4)] for f in solved))
        lines += ["## Contributions at the faulted terminal", "", "Phase values are phasors. Magnitudes add up only when the angles agree.", ""]
        lines += _table(["Terminal", "Element", "Side", "Ia (kA)", "Ib (kA)", "Ic (kA)", "3 I0 (kA)"], (
            [f["terminal_id"], c["element_id"], c["side"], *(_n(c["currents"][k]["magnitude"], 4) for k in ("i_a", "i_b", "i_c", "earth"))]
            for f in solved for c in f["contributions"]))
    return "\n".join(lines + _provenance(result))


PLANT_TITLES = {"motor_starting": "Motor starting report", "harmonic": "Harmonic report", "protection": "Protection coordination report", "arc_flash": "Arc flash report",
                "ansi_duty": "ANSI fault duty report", "voltage_stability": "Voltage stability report", "unbalanced_load_flow": "Unbalanced load flow report",
                "transient_stability": "Transient stability report", "optimal_power_flow": "Optimal power flow report",
                "capacitor_placement": "Capacitor placement report", "battery_sizing": "Battery sizing report"}


def _cell(value, digits):
    return "-" if value is None else value.replace("|", "/") if isinstance(value, str) else _n(value, digits)


def render_plant_study(result, diagnostics=()):
    """Every plant study has the same frame: facts, checks, tables, working, assumptions."""
    lines = [f"# {PLANT_TITLES[result['study']]}", "", f"Network: {result['network_id']}", f"Scenario: {result['scenario_id'] or 'base data'}", f"Method: {result['method']}", ""]
    notes = [d["message"] for d in diagnostics] + list(result["messages"])
    lines += ["## Messages", "", *([f"- {text}" for text in notes] or ["No messages."]), ""]
    if result["summary"]:
        lines += ["## Summary", "", *(f"- {f['label']}: {_cell(f['value'], f['digits'])} {f['unit']}".rstrip() for f in result["summary"]), ""]
    lines += ["## Limits exceeded", ""]
    if result["violations"]:
        lines += _table(["Element", "Check", "Value", "Limit"], ([v["element_id"], v["kind"], _n(v["value"]), f"{_n(v['limit'])} {v['unit']}"] for v in result["violations"]))
    else:
        unsure = any(text.startswith("Not verified") for text in result["messages"])
        lines += ["None of the limits in the command is exceeded." if result["limits_checked"] else "What could be checked is kept, but some checks stay open. See the messages." if unsure else "No limit was given, so nothing was checked.", ""]
    for t in result["tables"]:
        head = [f"{c['label']} ({c['unit']})" if c["unit"] else c["label"] for c in t["columns"]]
        rows = ([_cell(v, c["digits"]) for v, c in zip(r["cells"], t["columns"], strict=True)] for r in t["rows"])
        lines += [f"## {t['title']}", "", *([t["note"], ""] if t["note"] else []), *(_table(head, rows) if t["rows"] else ["Nothing to list.", ""])]
    if result["charts"]:
        lines += [f"Charts in the workbench and in results.json: {', '.join(c['title'].lower() for c in result['charts'])}.", ""]
    lines += ["## Working", "", *(f"- {text}" for text in result["working"]), "", "## Assumptions", "", *(f"- {text}" for text in result["assumptions"]), ""]
    return "\n".join(lines + _provenance(result))
