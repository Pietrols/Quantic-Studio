"""qe power: run the native power engines on a network v1 file."""
import json
import sys
from pathlib import Path

from qe_power.native.contingency import run_contingencies
from qe_power.native.fault import run_short_circuit
from qe_power.native.loadflow.register import run_load_flow
from qe_power.native.study import run_plant_study
from qe_report import PDFRenderError, render_pdf
from qe_report.native import (
    render_contingency,
    render_native_loadflow,
    render_plant_study,
    render_short_circuit,
)

STUDIES = {"loadflow": (run_load_flow, render_native_loadflow), "contingency": (run_contingencies, render_contingency),
           "shortcircuit": (run_short_circuit, render_short_circuit),
           "plant": (run_plant_study, render_plant_study)}  # motor starting, harmonics, protection and arc flash


def add_parser(commands):
    parser = commands.add_parser("power", help="Run Quantic's own power engines on a network v1 file")
    parser.add_argument("study", choices=sorted(STUDIES))
    parser.add_argument("network", help="Network v1 JSON file")
    parser.add_argument("--study-command", required=True, metavar="FILE", help="Study command JSON file")
    parser.add_argument("--scenario", help="Operating scenario id; base data when omitted")
    parser.add_argument("--grid", action="append", help="Grid id to include; repeat for several, all when omitted")
    parser.add_argument("--out", default="out", help="Folder for results.json and report.md")
    parser.add_argument("--report-format", choices=["markdown", "pdf"], default="markdown")


def run(args, print_diagnostics):
    """Exit codes as in qe study: 0 solved, 1 not solved, 2 invalid input or export failure."""
    try:
        network, command = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.network, args.study_command))
    except (OSError, ValueError) as exc:
        print(f"ERROR INPUT_READ: {exc}", file=sys.stderr)
        return 2
    study, render = STUDIES[args.study]
    result, diagnostics = study(network, command, args.scenario, args.grid)
    print_diagnostics(diagnostics)
    if result is None:
        return 2
    out = Path(args.out)
    try:
        report = render(result, [d.to_dict() for d in diagnostics])
        pdf = render_pdf(report) if args.report_format == "pdf" else None
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (out / "report.md").write_text(report, encoding="utf-8")
        # A Markdown-only rerun must not leave a PDF of an older run behind.
        (out / "report.pdf").unlink(missing_ok=True)
        if pdf is not None:
            (out / "report.pdf").write_bytes(pdf)
    except (OSError, PDFRenderError) as exc:
        print(f"ERROR REPORT_EXPORT: {exc}", file=sys.stderr)
        return 2
    solved = result["status"] in ("converged", "partial", "completed")
    print(f"{args.study}: {result['status']}. Wrote {out / 'results.json'} and {out / 'report.md'}")
    return 0 if solved else 1
