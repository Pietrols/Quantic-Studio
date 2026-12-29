import csv
import io
import json

from qe_report.pdf import render_pdf


def export(run, kind):
    meta = run["inputs"]
    if not meta["resource"]["redistribute"]:
        raise ValueError("Resource rights block portable exports")
    if kind == "json":
        return json.dumps(run, allow_nan=False).encode()
    if kind == "csv":
        data = io.StringIO()
        writer = csv.writer(data)
        writer.writerow(
            ["run_id", "start", "end", "grid", *[k + "_kw" for k in run["totals_kwh"]]]
        )
        for r in run["intervals"]:
            writer.writerow(
                [
                    run["run_id"],
                    r["start"],
                    r["end"],
                    int(r["grid"]),
                    *(r["kw"][k] for k in run["totals_kwh"]),
                ]
            )
        return data.getvalue().encode()
    if kind not in ("md", "pdf"):
        raise ValueError("Unknown report format")
    d = meta["design"]
    p = run["provenance"]
    lines = [
        "# Quantic Studio | Solar screening",
        f"Variant {d['variant']} at meter {d['meter']}",
        "Run " + run["run_id"],
        run["method"],
        f"{p['start']} to {p['end']}",
        "Source SHA-256 " + p["raw_sha256"],
        "Series SHA-256 " + p["canonical_sha256"],
        "Reporting timezone " + meta["resource"]["timezone"],
        "Site and rating source " + d["source"],
        "Weather source " + meta["resource"]["supplier"],
        "Annual potential AC (kWh) "
        + str(
            run["annual_ac_kwh"] if run["annual_ac_kwh"] is not None else "unavailable"
        ),
        "Specific potential yield (kWh/kWp) " + str(run["specific_kwh_kwp"]),
        "AC is potential before outage and delivery limits. Grid-following only.",
        "Fixed operating voltage, one efficiency, fixed transformer loss fraction.",
        "No shading, spectral correction, islanding, reactive study or network validation.",
        "## Period energy",
        "| Stage | kWh |",
        "| --- | ---: |",
    ]
    lines.extend(f"| {k} | {v:.6f} |" for k, v in run["totals_kwh"].items())
    lines.extend(
        [
            "",
            "## Monthly energy (kWh)",
            "| Month | Potential AC | Imports | Exports | Unmet |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for m, v in run["monthly_kwh"].items():
        lines.append(
            f"| {m} | {v['ac']:.4f} | {v['grid_import']:.4f} | {v['grid_export']:.4f} | {v['unmet']:.4f} |"
        )
    markdown = "\n".join(lines)
    return render_pdf(markdown) if kind == "pdf" else markdown.encode()
