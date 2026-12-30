"""Pure offline PV yield report."""


def render_report(*, project_name, model, request, result):
    execution, coverage = result["execution"], result["coverage"]
    weather = result["weather"]
    lines = ["# Solar PV yield report", "", f"Project: {project_name}", f"Site: {model['name']}",
             f"Status: **{execution['status']}**", f"Weather: {weather['classification']} ({weather['citation']})",
             f"Weather SHA-256: {weather['sha256']}", f"Weather licence: {weather['licence']}",
             "", "## Coverage and energy", "",
             f"Valid intervals: {coverage['valid_intervals']} of {coverage['expected_intervals']}",
             f"Missing or unprocessed: {coverage['missing_intervals']}; invalid: {coverage['invalid_intervals']}",
             f"Covered-period AC energy: {result['period']['ac_energy_wh']:.3f} Wh",
             "Annual AC energy: " + (f"{result['annual']['ac_energy_wh']:.3f} Wh" if result["annual"] else "Not reported (incomplete calendar-year coverage)"),
             "", "| UTC period start | UTC period end | AC energy (Wh) | Complete |", "|---|---|---|---|"]
    for month in result["monthly"]:
        lines.append(f"| {month['start']} | {month['end']} | {month['ac_energy_wh']:.3f} | {month['complete']} |")
    lines.extend(["", "## Method and limitations", "",
                  "- NREL SPA at the interval midpoint; isotropic sky and ground diffuse.",
                  "- Explicit weather, temperature model, module and inverter parameters.",
                  "- PVWatts v5 DC and inverter; clipping and ordered irradiance, DC and AC losses.",
                  "- No shading geometry, real wind cooling, bankability or IEC compliance claim.",
                  "- Synthetic weather represents a scenario, not a forecast.",
                  "- Stops at the first missing/invalid interval; no gap filling or annualisation.", "",
                  "## Named loss chain", ""])
    lines.extend(f"- {loss['name']}: {loss['fraction']:.4%}, {loss['stage']} stage" for loss in model["losses"])
    lines.extend(["", "## Calculation trace", ""])
    for check in execution["working"]:
        terms = ", ".join(f"{n}={v['value']:.6g} {v['unit']}" for n,v in check["substitutions"].items())
        lines.append(f"- {check['equation']}: {terms}; result {check['result']['value']:.6g} {check['result']['unit']}. {check['source']['citation']}, {check['source']['locator']}.")
    lines.extend(["", "## Diagnostics", ""])
    lines.extend([f"- {d['code']}: {d['message']}" for d in execution["diagnostics"]] or ["No execution diagnostics."])
    lines.extend(["", "## Provenance", ""])
    lines.extend(f"- {key}: {value}" for key,value in execution["provenance"].items())
    lines.extend(f"- {item['role']}: {item['path']} ({item['sha256']})" for item in execution["input_files"])
    return "\n".join(lines) + "\n"
