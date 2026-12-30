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
        tagged = "quality_hours" in run["provenance"]
        extra = [
            *run["intervals"][0]["storage"],
            *run["intervals"][0].get("standalone", {}),
        ]
        writer.writerow(
            [
                "run_id",
                "start",
                "end",
                "grid",
                *(["quality"] if tagged else []),
                *[k + "_kw" for k in run["totals_kwh"]],
                *extra,
            ]
        )
        for r in run["intervals"]:
            writer.writerow(
                [
                    run["run_id"],
                    r["start"],
                    r["end"],
                    int(r["grid"]),
                    *([r["quality"]] if tagged else []),
                    *(r["kw"][k] for k in run["totals_kwh"]),
                    *((r["storage"] | r.get("standalone", {}))[k] for k in extra),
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
        "Declared interval quality (hours): "
        + (
            ", ".join(f"{k}: {v:g}" for k, v in sorted(p["quality_hours"].items()))
            if "quality_hours" in p
            else "not supplied"
        ),
        "Quality labels are source declarations, not independent verification.",
        "Annual potential AC (kWh) "
        + str(
            run["annual_ac_kwh"] if run["annual_ac_kwh"] is not None else "unavailable"
        ),
        "Specific potential yield (kWh/kWp) " + str(run["specific_kwh_kwp"]),
        "AC is potential before outage and delivery limits. DC charging precedes inverter clipping.",
        "Default fixed DC operating voltage or optional tabulated IV, one inverter efficiency, optional AC feeder and transformer idle loss.",
        "Scalar optical factors. No reactive study or network validation.",
        "## Read this before you use the numbers",
        *("- " + note for note in run["notices"]),
        "",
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
    if meta["battery"]:
        b = meta["battery"]
        lines.extend(
            [
                "",
                "## Battery",
                f"{b['coupling']} / {b['strategy']} / backup enabled {b['backup']}",
                f"Opening {b['initial_kwh']} kWh / closing {run['intervals'][-1]['storage']['closing_kwh']:.4f} kWh",
                "PV charging only. Discharge cannot be exported.",
            ]
        )
    else:
        lines.append("\nNo storage or backup in the grid study.")
    if meta["optics"]:
        lines.extend(
            [
                "",
                "## Optics",
                "Direct beam obstruction at substring centres. Ideal bypass approximation.",
                "Rear contribution uses the infinite-row model. Finite edges are not resolved.",
            ]
        )
    for name, results in run["analyses"].items():
        lines.extend(["", "## " + name.replace("_", " ").title()])
        if name == "standalone":
            lines.append(
                "Separate isolated bus comparison without storage. Do not add to the grid totals."
            )
        elif name == "uncertainty":
            lines.append("User-supplied scenarios only. No measured accuracy claim.")
        elif name == "bill":
            lines.append(
                "Observed interval peaks per local month. No partial-month proration."
            )
        lines.extend(
            f"{key} = {value}"
            for key, value in results.items()
            if not isinstance(value, (dict, list))
        )
        if name == "projection":
            lines.extend(
                [
                    "Repeat of one local year with user-supplied assumptions.",
                    "| Year | AC kWh | Cash | NPV |",
                    "| --- | ---: | ---: | ---: |",
                ]
            )
            for row in results["years"]:
                lines.append(
                    f"| {row['year']} | {row['ac_kwh']:.3f} | {row.get('cash', '-')} | {row.get('npv', '-')} |"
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
        "Changed options "
        + ", ".join(
            k
            for k in (
                "battery",
                "life",
                "tariff",
                "uncertainty",
                "island",
                "optics",
                "iv",
            )
            if a["inputs"][k] != b["inputs"][k]
        ),
        "Positive difference means B exceeds A. Energy in kWh for covered intervals only.",
        "No reactive flow or network suitability assessment.",
        "Imports avoided use served load without PV as the reference and include auxiliary demand.",
        "AC is potential before grid outages. Clipping precedes the meter export constraint.",
        "| Energy | A | B | B minus A |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in dict.fromkeys([*a["totals_kwh"], *b["totals_kwh"]]):
        x = a["totals_kwh"].get(key, 0.0)
        y = b["totals_kwh"].get(key, 0.0)
        lines.append(f"| {key} | {x:.5f} | {y:.5f} | {y - x:.5f} |")
    for name, r in (("A", a), ("B", b)):
        lines.append(f"\n## {name}: read this before you use the numbers")
        lines.extend("- " + note for note in r["notices"])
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
