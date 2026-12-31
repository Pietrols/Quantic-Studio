"""Terminal runner: python -m qe_circuit run model.json --out results/run-1"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def run(args):
    from qe_core.simulation import validate_result

    from .compile import compile_model
    from .measure import step_info, summary
    from .report import markdown, svg
    from .study import first_step, transient
    from .waveforms import WaveformReader

    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"{args.model} cannot be read: {exc}", file=sys.stderr)
        return 2
    if not isinstance(model, dict):
        print(f"{args.model} is not a model: expected one JSON object", file=sys.stderr)
        return 2
    folder = Path(args.out or Path(args.model).with_suffix("").name + "-result")
    if (folder / "waveforms.bin").exists():
        print(f"{folder} already holds a run; choose another folder with --out", file=sys.stderr)
        return 2

    def progress(share):
        if sys.stderr.isatty():
            print(f"\r{100 * share:5.1f} %", end="", file=sys.stderr)

    result = transient(model, folder, progress=progress, working_at=args.working_at or [])
    folder.mkdir(parents=True, exist_ok=True)
    readings, steps = [], {}
    for item in args.step or []:
        label, given, final = item.rpartition("=")
        try:
            steps[label if given else item] = float(final) if given else None
        except ValueError:
            steps[item] = None
    if result["status"] != "failed" and result["waveforms"]:
        result["working"] = first_step(compile_model(model)) + result["working"]
        reader = WaveformReader(folder / "waveforms")
        rows = reader.read()
        curves = [(s["label"], [tuple(p) for p in reader.view(s["label"], 1000)]) for s in reader.header["signals"]]
        (folder / "plot.svg").write_text(svg(model["name"], curves), encoding="utf-8")
        for k, signal in enumerate(reader.header["signals"], 1):
            found = summary(rows[:, 0], rows[:, k]) | (step_info(rows[:, 0], rows[:, k], steps[signal["label"]]) if signal["label"] in steps else {})
            for name, value in found.items():
                if value is not None:
                    readings.append((signal["label"], name.replace("_", " "), f"{value:.6g}"))
        with open(folder / "data.csv", "w", encoding="utf-8") as out:
            out.write(",".join(["t [s]", *(f"{s['label']} [{s['unit']}]" for s in reader.header["signals"])]) + "\n")
            out.writelines(",".join(repr(float(v)) for v in row) + "\n" for row in rows)
    assert not validate_result(result), validate_result(result)
    (folder / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    (folder / "working.md").write_text(markdown(result, model.get("name", "Model"), readings), encoding="utf-8")
    for d in result["diagnostics"]:
        ref = d.get("element_ref")
        print(f"{d['severity']}: {ref['element_id'] + ', ' + ref['field'] + ': ' if ref else ''}{d['message']} [{d['code']}]", file=sys.stderr)
    for signal, name, value in readings:
        print(f"{signal}: {name} = {value}")
    print(f"{result['status']}: {folder}")
    return 0 if result["status"] == "complete" else 1


def script(args):
    """Runs a program of the command window: text to the terminal, plots as SVG files."""
    from .errors import CircuitError
    from .lang.session import Session
    from .report import svg
    try:
        program = Path(args.program).read_text(encoding="utf-8")
        models = {}
        for item in args.model or []:
            name, given, path = item.partition("=")
            path = Path(path if given else item)
            models[name if given else path.stem] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"A file cannot be read: {exc}", file=sys.stderr)
        return 2
    session, code = Session(models, max_seconds=args.seconds), 0
    try:
        session.run(program)
    except CircuitError as exc:
        code = f"error: {exc.message} [{exc.code}]"
    count = 0
    for out in session.outputs:
        if out.kind == "text":
            print(out.text)
        else:
            count += 1
            folder = Path(args.out)
            folder.mkdir(parents=True, exist_ok=True)
            plot = dict(out.plot)
            path = folder / f"plot-{count}.svg"
            path.write_text(svg(plot.pop("title"), plot.pop("curves"), **plot), encoding="utf-8")
            print(f"[{out.text}: {path}]")
    if code:
        print(code, file=sys.stderr)
    return 1 if code else 0


def blocks(args):
    from . import library  # noqa: F401
    from .base import REGISTRY, REQUIRED
    for name, cls in sorted(REGISTRY.items()):
        if args.name in (None, name):
            print(f"{name}: {cls.title}")
            if args.name:
                for field, spec in cls.P.items():
                    default = "required" if spec.default is REQUIRED else f"default {spec.default}"
                    print(f"  {field} [{spec.unit}] {spec.kind}, {default}{'. ' + spec.help if spec.help else ''}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m qe_circuit", description="Quantic Studio: circuits and control")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("run", help="simulate a model")
    p.add_argument("model")
    p.add_argument("--out", help="folder of the results")
    p.add_argument("--working-at", type=float, action="append", metavar="T", help="also show the working at this time")
    p.add_argument("--step", action="append", metavar="SIGNAL[=FINAL]",
                   help="read this signal as a step response; give the final value when the run stops before it settles")
    p.set_defaults(call=run)
    p = commands.add_parser("script", help="run a program of the command window")
    p.add_argument("program")
    p.add_argument("--model", action="append", metavar="[NAME=]FILE", help="a drawn model that the program may use")
    p.add_argument("--out", default="plots", help="folder for the plots")
    p.add_argument("--seconds", type=float, default=30.0, help="time limit")
    p.set_defaults(call=script)
    p = commands.add_parser("blocks", help="list the element catalogue, or the fields of one element")
    p.add_argument("name", nargs="?")
    p.set_defaults(call=blocks)
    args = parser.parse_args(argv)
    return args.call(args)


if __name__ == "__main__":
    sys.exit(main())
