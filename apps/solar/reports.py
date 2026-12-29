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
        "Scalar optical factors. No shading, islanding, reactive study or network validation.",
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


def compare(a, b, kind):
    if a["basis"] != b["basis"]:
        raise ValueError("Different meter, site or interval basis")
    if not all(r["inputs"]["resource"]["redistribute"] for r in (a, b)):
        raise ValueError("Resource rights block portable exports")
    if kind not in ("md", "pdf"):
        raise ValueError("Unknown report format")
    left, right = (r["inputs"]["design"] for r in (a, b))
    lines = [
        "# Mine energy comparison",
        "Meter " + left["meter"],
        "A " + left["variant"] + " / " + a["run_id"],
        "B " + right["variant"] + " / " + b["run_id"],
        "Common study basis " + a["basis"],
        a["provenance"]["start"] + " to " + a["provenance"]["end"],
        "Changed design fields " + ", ".join(k for k in left if left[k] != right[k]),
        "Positive difference means B exceeds A. Energy in kWh for covered intervals only.",
        "Grid-following. No backup supply, reactive flow or network suitability assessment.",
        "Imports avoided use served load without PV as the reference and include auxiliary demand.",
        "AC is potential before grid outages. Clipping precedes the meter export constraint.",
        "| Energy | A | B | B minus A |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key, x in a["totals_kwh"].items():
        y = b["totals_kwh"][key]
        lines.append(f"| {key} | {x:.5f} | {y:.5f} | {y - x:.5f} |")
    for name, r in (("A", a), ("B", b)):
        lines.append(f"\n## {name} operating points")
        for key, index in r["peaks"].items():
            if index is None:
                lines.append(key + " unavailable")
            else:
                row = r["intervals"][index]
                lines.append(
                    f"{key} at {row['start']} / interval {index + 1} / {row['kw'][key]:.5f} kW"
                )
    body = "\n".join(lines)
    return render_pdf(body) if kind == "pdf" else body.encode()
