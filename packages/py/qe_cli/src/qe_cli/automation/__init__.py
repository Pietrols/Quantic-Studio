"""qe automation: check and run the automation studies of a project folder, with the functions that the API uses."""
import json
import sys
from importlib.metadata import version
from pathlib import Path

from qe_core.automation import validate_automation
from qe_plc.run import ENGINE, check_document, input_hash, limit_assessment, prepare, run_study
from qe_report import PDFRenderError, render_pdf
from qe_report.plc.automation import render_automation


def add_parser(commands):
    parser = commands.add_parser("automation", help="Check or run the automation studies of a project folder")
    parser.add_argument("action", choices=["check", "run"])
    parser.add_argument("project", help="Folder with automation.json")
    parser.add_argument("--study", help="Study id; needed to run")
    parser.add_argument("--out", default="out", help="Folder for results.json, trace.json and report.md")
    parser.add_argument("--report-format", choices=["markdown", "pdf"], default="markdown")


def run(args, print_diagnostics):
    """Exit codes as in qe study: 0 every scan completed, 1 stopped by a fault, 2 invalid input or export failure."""
    try:
        document = json.loads((Path(args.project) / "automation.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ERROR INPUT_READ: {exc}", file=sys.stderr)
        return 2
    if args.action == "check":
        found = check_document(document)
        print_diagnostics(found)
        bad = sum(d.severity == "error" for d in found)
        print(f"check: {bad} errors, {len(found) - bad} warnings")
        return 2 if bad else 0
    problems = [d for d in validate_automation(document) if d.severity == "error"]
    if problems:
        print_diagnostics(problems)
        return 2
    study = next((s for s in document["studies"] if s["id"] == args.study), None)
    if study is None:
        print(f"ERROR UNKNOWN_STUDY: --study is one of {', '.join(s['id'] for s in document['studies']) or 'none; the project has no study'}", file=sys.stderr)
        return 2
    result, trace, found = run_study(document["model"], study)
    print_diagnostics(found)
    if result is None:
        return 2
    whole = result["status"] == "complete"
    envelope = {"run_id": "command line", "engine": ENGINE, "engine_version": version("qe-plc"), "input_hash": input_hash(prepare(document["model"], study).value["run"]),
                "convergence": "converged" if whole else "not_converged", "limit_assessment": limit_assessment(result), "valid_result": whole, "diagnostics": [d.to_dict() for d in found]}
    out = Path(args.out)
    try:
        report = render_automation(result, trace, envelope, "current")
        pdf = render_pdf(report) if args.report_format == "pdf" else None
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps({"envelope": envelope, "result": result}, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (out / "trace.json").write_text(json.dumps(trace, allow_nan=False) + "\n", encoding="utf-8")
        (out / "report.md").write_text(report, encoding="utf-8")
        # A Markdown-only rerun must not leave a PDF of an older run behind.
        (out / "report.pdf").unlink(missing_ok=True)
        if pdf is not None:
            (out / "report.pdf").write_bytes(pdf)
    except (OSError, PDFRenderError) as exc:
        print(f"ERROR REPORT_EXPORT: {exc}", file=sys.stderr)
        return 2
    amount = f"{result['scans']} task runs" if study["kind"] == "resource" else f"{result['scans']} of {result['scans_asked']} scans"
    amount += {"passed": ", limits kept", "violated": ", limits violated"}.get(envelope["limit_assessment"], "")
    print(f"{study['id']}: {amount}. Wrote {out / 'results.json'} and {out / 'report.md'}")
    return 0 if whole else 1
