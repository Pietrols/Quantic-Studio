"""Markdown reports for the native power engines (WP-3.43)."""

def _n(value, digits=3):
    return "-" if value is None else f"{value:.{digits}f}"


def _table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(row) + " |" for row in rows), ""]


def _violation(row):
    digits, unit = (1, " %") if row["unit"] == "percent" else (4, " pu")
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
    if state.get("tap_positions") or state.get("at_reactive_limit"):
        lines += ["## Controls", ""]
        lines += [f"- {name}: tap {position}" for name, position in state.get("tap_positions", {}).items()]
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
