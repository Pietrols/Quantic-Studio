"""qe circuit: check and run the circuits of a project folder and list their parts, with the functions that the API uses."""
import json
import shutil
import sys
from importlib.metadata import version
from pathlib import Path

from qe_circuit.project import (
    ENGINE,
    STUDIES,
    WaveformError,
    bill_of_materials,
    check_document,
    find,
    input_hash,
    parse_goals,
    record,
    refusals,
    run_circuit,
    validate_document,
)
from qe_circuit.rules import bill_csv
from qe_report import PDFRenderError
from qe_report.circuit import render_circuit_page, render_circuit_report

FILES = ("results.json", "model.json", "report.md", "report.pdf", "waveforms.json", "waveforms.bin")


def add_parser(commands):
    parser = commands.add_parser("circuit", help="Check or run the circuits of a project folder, or list their parts")
    parser.add_argument("action", choices=["check", "run", "bill"])
    parser.add_argument("project", help="Folder with circuits.json")
    parser.add_argument("--circuit", help="Id of the circuit; needed to run when there are several")
    parser.add_argument("--out", default="out", help="Folder for results.json, model.json, the waveforms and the report")
    parser.add_argument("--study", choices=list(STUDIES), default="transient", help="; ".join(f"{k}: {v}" for k, v in STUDIES.items()) + ". The last two show the instruments and have no waveforms and no report")
    parser.add_argument("--goal", action="append", metavar="SIGNAL=VALUE", help="Value that a signal goes to, when the run ends before it is at rest")
    parser.add_argument("--band", type=float, default=0.02, help="Band of the settling time, 0.02 for 2 percent")
    parser.add_argument("--report-format", choices=["markdown", "pdf"], default="markdown")


def run(args, print_diagnostics):
    """Exit codes as in qe study: 0 reached the stop time, 1 ended before it, 2 invalid input or export failure."""
    try:
        document = json.loads((Path(args.project) / "circuits.json").read_text(encoding="utf-8"))
        goals = parse_goals(args.goal)
        if not 0 < args.band < 1:
            raise ValueError("--band is a part between 0 and 1")
    except (OSError, ValueError) as exc:
        print(f"ERROR INPUT_READ: {exc}", file=sys.stderr)
        return 2
    if args.action == "check":
        circuits, problems = check_document(document)
        found = [*problems, *(d for c in circuits for d in c["diagnostics"])]
        print_diagnostics(found)
        bad = sum(d.severity == "error" for d in found)
        print(f"check: {len(circuits)} circuits, {bad} errors, {len(found) - bad} warnings")
        return 2 if bad else 0
    problems = validate_document(document)
    if problems:
        print_diagnostics(problems)
        return 2
    names = [c["model"]["model_id"] for c in document["circuits"]]
    row = find(document, args.circuit) if args.circuit else document["circuits"][0] if len(names) == 1 else None
    if row is None:
        print(f"ERROR UNKNOWN_CIRCUIT: --circuit is one of {', '.join(names) or 'none; the project has no circuit'}", file=sys.stderr)
        return 2
    model, out = row["model"], Path(args.out)
    problems = refusals(model)
    if problems:
        print_diagnostics(problems)
        return 2
    if args.action == "bill":
        print(bill_csv(bill_of_materials(model)), end="")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    pending = out / ".pending"
    shutil.rmtree(pending, ignore_errors=True)
    try:
        result = run_circuit(model, pending, report=lambda part: print(f"\r{100 * part:5.1f} %", end="", file=sys.stderr) if sys.stderr.isatty() else None, study=args.study)
        print_diagnostics(result["diagnostics"])
        whole = result["status"] == "complete"
        envelope = {"run_id": "command line", "engine": ENGINE, "engine_version": version("qe-circuit"), "input_hash": input_hash(model), "lifecycle": "completed",
                    "convergence": "converged" if whole else "not_converged", "valid_result": whole, "diagnostics": result["diagnostics"]}
        texts = {"results.json": json.dumps({"envelope": envelope, "result": result}, indent=2, allow_nan=False) + "\n", "model.json": json.dumps(model, indent=2, allow_nan=False) + "\n"}
        page, signals = None, []
        if args.study == "transient":
            shown = model, result, envelope, record(model, result, pending, goals, args.band)
            texts["report.md"], signals = render_circuit_report(*shown), shown[3]["signals"]
            page = render_circuit_page(*shown) if args.report_format == "pdf" else None
        # Files of an older run must not stay beside those of this one.
        for name in FILES:
            (out / name).unlink(missing_ok=True)
        for file in pending.iterdir() if pending.is_dir() else ():
            file.replace(out / file.name)
        for name, text in texts.items():
            (out / name).write_text(text, encoding="utf-8")
        if page is not None:
            (out / "report.pdf").write_bytes(page)
    except (OSError, PDFRenderError, WaveformError) as exc:
        print(f"ERROR REPORT_EXPORT: {exc}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(pending, ignore_errors=True)
    for s in signals:
        step, end = s["step"], s["summary"]["final"] if s["summary"] else None
        print(f"{s['label']}: final {end:.6g}" + (f", overshoot {step['overshoot_percent']:.6g} %" if step else "") + "".join(f", {text} {step[key]:.6g} s" for key, text in (("peak_time_s", "peak after"), ("rise_time_s", "rise time"), ("settling_time_s", "settling time")) if step and step[key] is not None))
    for m in (result.get("values") or {}).get("instruments", []):
        print(f"{m['element'].partition('/')[2]} ({m['title']}): " + ", ".join((f"{r['of']} " if r["of"] else "") + f"{r['name'].lower()} {r['text']}" for r in m["rows"]) + (f". {m['note']}" if m["note"] else ""))
    print(f"{'complete' if whole else 'ended before the stop time' if args.study == 'transient' else 'failed'}: {out}")
    return 0 if whole else 1
