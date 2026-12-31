"""Terminal runner: python -m qe_circuit run model.json --out results/run-1"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

UNIT = {"w": "W", "a": "A", "c": "degrees"}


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


def study(args):
    """One study of a circuit, from a model file or a SPICE netlist."""
    from qe_core.simulation import validate_result

    from .circuit import studies
    from .circuit.netlist import read
    from .errors import CircuitError
    from .report import markdown, svg

    try:
        text = Path(args.model).read_text(encoding="utf-8")
        if args.model.lower().endswith(".json"):
            model, temperature, studied = json.loads(text), 27.0, []
        else:
            found = read(text, Path(args.model).stem)
            model, temperature, studied = found.model, found.temperature, found.studies
            for line, note in found.notes:
                print(f"warning: line {line}: {note}", file=sys.stderr)
    except (OSError, ValueError) as exc:
        message = exc.message if isinstance(exc, CircuitError) else exc
        print(f"{args.model} cannot be read: {message}", file=sys.stderr)
        return 2
    temperature = args.temperature if args.temperature is not None else temperature
    folder = Path(args.out or f"{Path(args.model).stem}-{args.study}")
    if (folder / "result.json").exists():
        print(f"{folder} already holds a result; choose another folder with --out", file=sys.stderr)
        return 2
    lacks = {"dc": ("target", "values"), "ac": ("range",), "noise": ("range", "output", "source"), "fourier": ("frequency",), "losses": ("window",)}.get(args.study, ())
    missing = [f"--{name}" for name in lacks if getattr(args, name) is None]
    if missing:
        print(f"The study {args.study} needs {' and '.join(missing)}", file=sys.stderr)
        return 2
    try:
        frequencies = studies.frequencies(*args.range[:2], int(args.range[2]) if len(args.range) > 2 else 20) if args.range else None
    except CircuitError as exc:
        print(exc.message, file=sys.stderr)
        return 2
    k = {"temperature": temperature}
    # What the .tran line of a netlist asks for, unless the command says otherwise.
    start = "given" if args.given_start else "rest" if args.rest_start else next((s["start"] for s in studied if s["study"] == "transient"), "auto")
    if args.study == "op":
        result = studies.operating_point(model, **k)
    elif args.study == "dc":
        a, b, n = args.values
        result = studies.dc_sweep(model, args.target, [a + (b - a) * j / max(int(n) - 1, 1) for j in range(int(n))], **k)
    elif args.study == "ac":
        result = studies.ac(model, frequencies, **k)
    elif args.study == "noise":
        result = studies.noise(model, args.output, args.source, frequencies, **k)
    elif args.study == "fourier":
        result = studies.fourier(model, args.frequency, start=start, **k)
    elif args.study == "losses":
        from .circuit.losses import losses
        try:
            cooling = json.loads(Path(args.cooling).read_text(encoding="utf-8")) if args.cooling else None
        except (OSError, ValueError) as exc:
            print(f"{args.cooling} cannot be read: {exc}", file=sys.stderr)
            return 2
        result = losses(model, *args.window, start="rest" if args.rest_start else "given", ambient=args.ambient, cooling=cooling, sink=args.sink)
    else:
        result = studies.transient(model, folder, start=start, **k)
    folder.mkdir(parents=True, exist_ok=True)
    assert not validate_result(result), validate_result(result)
    (folder / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    rows, values = [], result.get("values", {})
    for p in values.get("points", []):
        rows.append((p["label"], "at rest", f"{p['value']:.6g} {p['unit']}"))
    for name, found in values.get("devices", {}).items():
        rows += [(name, key, f"{v:.6g}" if isinstance(v, float) else v) for key, v in found.items()]
    for s in values.get("signals", []):
        rows.append((s["label"], "THD", "none" if s["thd"] is None else f"{100 * s['thd']:.4g} %"))
        rows += [(s["label"], f"harmonic {n}", f"{a:.6g} {s['unit']} at {q:.4g} deg") for n, (a, q) in enumerate(zip(s["amplitudes"], s["phases_deg"], strict=True), 1)]
    for s in values.get("switches", []):
        rows += [(s["element"], key[: key.rindex("_")].replace("_", " "), f"{v:.6g} {UNIT[key[key.rindex('_') + 1:]]}") for key, v in s.items() if key != "element"]
    if "balance" in values:
        rows += [("balance", key.removesuffix("_w"), "none" if v is None else f"{v:.6g} W" if key.endswith("_w") else f"{100 * v:.5g} %") for key, v in values["balance"].items()]
    if "sink" in values:
        rows += [("sink", key.replace("_k_per_w", ""), "any" if v is None else f"{v:.5g} K/W") for key, v in values["sink"].items() if key.endswith("_k_per_w")]
    if "output_rms_v" in values:
        rows.append(("output", "noise over the range", f"{values['output_rms_v']:.6g} V rms"))
        rows += [(s["part"], "share of the noise", f"{100 * s['share']:.4g} %") for s in values["shares"][:10]]
    if "axis" in values:
        axis, log = values["axis"], args.study in ("ac", "noise")
        for key, unit, file in (("decibel", "dB", "size"), ("phase_deg", "degrees", "phase"), ("values", "", "plot")):
            curves = [(c["label"], [(x, y) for x, y in zip(axis["values"], c[key], strict=True) if y is not None]) for c in values["curves"] if key in c]
            if curves:
                (folder / f"{file}.svg").write_text(svg(f"{model['name']}: {args.study}", curves, x_label=f"{axis['label']} in {axis['unit']}", y_label=unit or curves[0][0], log_x=log), encoding="utf-8")
    if result["waveforms"]:
        from .waveforms import WaveformReader
        reader = WaveformReader(folder / result["waveforms"])
        (folder / "plot.svg").write_text(svg(model["name"], [(s["label"], [tuple(p) for p in reader.view(s["label"], 1000)]) for s in reader.header["signals"]]), encoding="utf-8")
    (folder / "working.md").write_text(markdown(result, model.get("name", "Circuit"), rows), encoding="utf-8")
    for d in result["diagnostics"]:
        ref = d.get("element_ref")
        print(f"{d['severity']}: {ref['element_id'] + ', ' + ref['field'] + ': ' if ref else ''}{d['message']} [{d['code']}]", file=sys.stderr)
    for signal, name, value in rows:
        print(f"{signal}: {name} = {value}")
    print(f"{result['status']}: {folder}")
    return 0 if result["status"] == "complete" else 1


def netlist(args):
    """A model as a SPICE netlist, or a netlist as a model."""
    from .circuit.netlist import read, write
    from .errors import CircuitError
    source, target = Path(args.source), Path(args.target)
    if target.exists():
        print(f"{target} exists already", file=sys.stderr)
        return 2
    try:
        text = source.read_text(encoding="utf-8")
        if source.suffix.lower() == ".json":
            out, notes = write(json.loads(text))
        else:
            found = read(text, source.stem)
            out, notes = json.dumps(found.model, indent=1) + "\n", list(found.notes)
            # A model holds no study, and these two change its numbers without a word.
            if found.temperature != 27.0:
                notes.append((".temp", f"the model does not hold the temperature; run its studies with --temperature {found.temperature:g}"))
            if any(s.get("start") == "given" for s in found.studies if s["study"] == "transient"):
                notes.append(("UIC", "the model does not hold the kind of start; run it with --given-start"))
    except (OSError, ValueError) as exc:
        print(f"{source} cannot be read: {exc.message if isinstance(exc, CircuitError) else exc}", file=sys.stderr)
        return 2
    target.write_text(out, encoding="utf-8")
    for place, note in notes:
        print(f"warning: {'line ' if isinstance(place, int) else ''}{place}: {note}", file=sys.stderr)
    print(target)
    return 0


def converter(args):
    """The definition of a ready converter, to be put under `systems` of a model."""
    from .circuit import converters
    from .errors import CircuitError
    if args.kind is None:
        for name, (_, title) in converters.KINDS.items():
            print(f"{name}: {title}")
        return 0
    try:
        text = json.dumps(converters.system(args.kind, args.averaged, args.name), indent=1)
    except CircuitError as exc:
        print(exc.message, file=sys.stderr)
        return 2
    print(text)
    return 0


def firmware(args):
    """A HEX or ELF file as the lines that go into the field `program` of a microcontroller."""
    from .digital.avr.files import FileFault, as_lines, read
    try:
        lines = as_lines(Path(args.file).read_bytes())
        image, eeprom, elf = read("\n".join(lines))
    except (OSError, FileFault, UnicodeDecodeError) as exc:
        print(f"{args.file} cannot be used: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(lines, indent=1))
    print(f"{len(image)} bytes of program, {len(eeprom)} of EEPROM" + (", with debug information" if elf and "." + "debug_info" in elf.sections else ""), file=sys.stderr)
    return 0


def debug(args):
    """A debugger in the terminal. Commands come from the keyboard or, with --commands, from the line."""
    from .digital.avr.debugger import Debugger
    from .errors import CircuitError
    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
        d = Debugger(model, args.out, args.part)
    except (OSError, ValueError, CircuitError) as exc:
        print(exc.message if isinstance(exc, CircuitError) else f"{args.model} cannot be read: {exc}", file=sys.stderr)
        return 2
    say = {"run": d.run, "step": d.step, "line": d.step_line, "over": lambda: d.step_line(False), "finish": d.finish}
    given = [c.strip() for c in args.commands.split(";")] if args.commands is not None else None
    print("commands: break PLACE, clear [PLACE], run, step, line, over, finish, vars, globals, regs, stack, mem ADDRESS COUNT, quit")
    while True:
        try:
            text = (given.pop(0) if given else "quit") if given is not None else input("> ").strip()
        except EOFError:
            text = "quit"
        word, _, rest = text.partition(" ")
        try:
            if word in say:
                s = say[word]()
                print(f"{s.reason} at {s.time_s:.9g} s, {s.cycles} cycles, address {s.address:#06x}" + (f", {s.function}, {s.file}:{s.line}" if s.file else "") + (f": {s.message}" if s.message else ""))
            elif word == "break":
                print(*(f"{a:#06x} {f}:{n}" if f else f"{a:#06x}" for a, f, n in d.break_at(int(rest, 0) if rest[:1].isdigit() else rest)), sep="\n")
            elif word == "clear":
                d.clear(rest or None)
            elif word in ("vars", "globals", "regs"):
                for name, value in {"vars": d.variables, "globals": d.globals, "regs": d.registers}[word]().items():
                    print(f"{name} = {value}")
            elif word == "stack":
                print(*(f"{f or '?'} {file or ''}:{line or ''} {a:#06x}" for f, file, line, a in d.stack()), sep="\n")
            elif word == "mem":
                at, _, count = rest.partition(" ")
                print(d.memory(int(at, 0), int(count or "16", 0)).hex(" "))
            elif word == "quit":
                break
            elif word:
                print(f"unknown command {word!r}")
        except CircuitError as exc:
            print(exc.message)
        except ValueError:
            print(f"cannot read {rest!r}")
    d.close()
    return 0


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
    p = commands.add_parser("study", help="study a circuit: a model (.json) or a SPICE netlist")
    p.add_argument("model")
    p.add_argument("--study", choices=("op", "dc", "ac", "noise", "tran", "fourier", "losses"), default="op")
    p.add_argument("--target", help="dc: what changes, such as V1.dc, R1.resistance, a parameter or temperature")
    p.add_argument("--values", type=float, nargs=3, metavar=("FROM", "TO", "POINTS"), help="dc: the values")
    p.add_argument("--range", type=float, nargs="+", metavar="HZ", help="ac, noise: lowest and highest frequency, then points per decade")
    p.add_argument("--output", help="noise: a node, or two nodes 'a, b'")
    p.add_argument("--source", help="noise: the source that counts as input")
    p.add_argument("--frequency", type=float, help="fourier: the fundamental in Hz")
    p.add_argument("--given-start", action="store_true", help="tran, fourier: begin from the initial values of capacitors and coils")
    p.add_argument("--rest-start", action="store_true", help="tran, fourier, losses: begin at rest, also when the netlist says UIC")
    p.add_argument("--window", type=float, nargs=2, metavar=("FROM", "TO"), help="losses: the part of the run that counts, whole periods")
    p.add_argument("--cooling", help='losses: file with {"switch": {"stages": [[K/W, s], ...], "to_sink": K/W, "limit": degrees}}')
    p.add_argument("--ambient", type=float, default=40.0, help="losses: temperature of the air in degrees Celsius")
    p.add_argument("--sink", type=float, help="losses: resistance of the common sink to the air in K/W; without it the largest allowed one is found")
    p.add_argument("--temperature", type=float, help="degrees Celsius")
    p.add_argument("--out", help="folder of the result")
    p.set_defaults(call=study)
    p = commands.add_parser("netlist", help="turn a model into a SPICE netlist, or a netlist into a model")
    p.add_argument("source")
    p.add_argument("target")
    p.set_defaults(call=netlist)
    p = commands.add_parser("converter", help="print a ready converter as a subsystem, or list them")
    p.add_argument("kind", nargs="?")
    p.add_argument("--averaged", action="store_true", help="mean values over a switching period instead of switches")
    p.add_argument("--name", help="ID of the subsystem")
    p.set_defaults(call=converter)
    p = commands.add_parser("firmware", help="turn a HEX or ELF file into the lines of the field program")
    p.add_argument("file")
    p.set_defaults(call=firmware)
    p = commands.add_parser("debug", help="run a model with a microcontroller step by step")
    p.add_argument("model")
    p.add_argument("--part", help="ID of the microcontroller when there are several")
    p.add_argument("--commands", help="commands separated by ; instead of the keyboard")
    p.add_argument("--out", default="debug-run", help="folder for what is recorded")
    p.set_defaults(call=debug)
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
