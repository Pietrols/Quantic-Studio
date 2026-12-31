"""Circuits of a project: models and drawings of CC-24 side by side in one document, and one run of one of them.

{"schema_version": "1.0.0", "circuits": [{"model": {...}, "diagram": {...}}]}

A circuit is known by the ID of its model. The document adds nothing to the contracts of its two parts.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import numpy as np
from qe_core import Diagnostic
from qe_core.simulation import fingerprint, validate_diagram, validate_model

from . import (
    library,  # noqa: F401  (fills the registry)
    meters,
)
from .catalogue import ports_of
from .circuit import studies
from .compile import ModelFault, compile_model, describe, make_part
from .errors import CircuitError
from .measure import crossing_time, effective, step_info, summary, value_at
from .rules import bill, rules, structure
from .study import transient
from .waveforms import WaveformError, WaveformReader

ENGINE = "qe_circuit"
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")           # it names a folder of results
MOST_CIRCUITS, MOST_BYTES = 200, 1_000_000_000
NAME = "waveforms"
SMALLEST_STEP = 0.02           # part of the whole travel of a signal, below which its end is taken for its beginning


def empty_document():
    return {"schema_version": "1.0.0", "circuits": []}


def _fault(code, message, identifier="circuits", field="$", kind="circuits"):
    return Diagnostic(code, message, {"element_type": kind, "element_id": str(identifier), "field": field})


def validate_document(data):
    """What must hold before a document is saved: its form, and drawings that show only what exists. A circuit with open inputs can be saved."""
    if not isinstance(data, dict) or set(data) != {"schema_version", "circuits"} or data["schema_version"] != "1.0.0" or not isinstance(data["circuits"], list):
        return [_fault("SCHEMA_INVALID", "Circuits need schema_version 1.0.0 and a list of circuits")]
    if len(data["circuits"]) > MOST_CIRCUITS:
        return [_fault("TOO_MANY", f"A project holds at most {MOST_CIRCUITS} circuits")]
    out, seen = [], set()
    for k, row in enumerate(data["circuits"]):
        if not isinstance(row, dict) or set(row) != {"model", "diagram"}:
            out.append(_fault("SCHEMA_INVALID", f"Circuit {k + 1} needs a model and a diagram, and nothing else"))
            continue
        found = validate_model(row["model"])
        out += found
        name = row["model"].get("model_id") if isinstance(row["model"], dict) else None
        if found and not isinstance(name, str):
            continue
        if not IDENTITY.fullmatch(name):
            out.append(_fault("ID_CHARACTERS", "The ID of a circuit begins with a letter or digit and holds up to 80 letters, digits, dots, dashes and underscores", name, "model_id", "model"))
        if name in seen:
            out.append(_fault("DUPLICATE_ID", f"Two circuits have the ID {name!r}", name, "model_id", "model"))
        seen.add(name)
        out += validate_diagram(row["diagram"], None if found else row["model"])
    return out


def check_circuit(model):
    """(ports of every element, diagnostics) of a model, complete or not. Nothing runs."""
    ports = {}
    for system in model.get("systems", []) if isinstance(model, dict) and isinstance(model.get("systems"), list) else []:
        rows = ports[system["id"]] = {}
        for element in system["elements"]:
            try:
                rows[element["id"]] = element_ports(element, model)
            except (CircuitError, TypeError, ValueError, KeyError):
                rows[element["id"]] = []                             # the check below names the reason
    try:
        ir = compile_model(model)
    except ModelFault as exc:
        return ports, exc.diagnostics
    except CircuitError as exc:
        return ports, [exc.diagnostic()]
    return ports, [*structure(model), *rules(ir)] if ir["parts"] else []


def refusals(model):
    """What stops a run. Warnings do not."""
    return [d for d in check_circuit(model)[1] if d.severity == "error"]


def bill_of_materials(model):
    """Rows of rules.bill. Raises CircuitError when the model is not complete."""
    ir, drawn = compile_model(model), {}
    systems = {s["id"]: s for s in model["systems"]}

    def visit(system, path):
        for e in system["elements"]:
            drawn[f"{path}/{e['id']}"] = e
            if e["type"] == "subsystem":
                visit(systems[e["system"]], f"{path}/{e['id']}")
    visit(systems[model["root_system"]], model["root_system"])
    return bill(ir, drawn)


def element_ports(element, model):
    if element["type"] == "subsystem":
        return [{"id": k, "kind": v} for k, v in describe(element, model).items()]
    from .base import lookup
    return ports_of(lookup(element["type"], element["id"]), element.get("parameters", {}))


def check_document(data):
    """Every circuit of a draft: [{"id", "ports", "diagnostics"}], and what is wrong with the document itself."""
    found = validate_document(data)
    if found:
        return [], found
    out = []
    for row in data["circuits"]:
        ports, problems = check_circuit(row["model"])
        out.append({"id": row["model"]["model_id"], "ports": ports, "diagnostics": problems})
    return out, []


def find(data, identifier):
    return next((r for r in data["circuits"] if r["model"]["model_id"] == identifier), None)


def input_hash(model):
    """The same fingerprint that the result of a run carries. Drawing, names and order of lists do not count."""
    return fingerprint(model)


STUDIES = {"transient": "over time", "operating_point": "at rest", "ac": "over frequency"}


def run_circuit(model, folder, *, seconds=None, report=None, study="transient"):
    """One study of STUDIES, with the readings of the instruments in values.instruments.

    A run over time writes its waveforms into `folder`. It ends by itself, with what it has, before `seconds` are over or the waveforms
    grow beyond a gigabyte. The other two have no waveforms.
    """
    if study == "ac":
        return meters.bode(model)
    if study == "operating_point":
        result = studies.operating_point(model)
        if result["status"] == "complete":
            result["values"]["instruments"] = meters.at_rest(_parts(model), result["values"]["points"])
        return result
    folder, begin, why = Path(folder), time.monotonic(), []

    def progress(part):
        if report:
            report(part)
        if seconds is not None and time.monotonic() - begin > seconds:
            why.append(("TIME_LIMIT", f"The run was ended after {seconds:.0f} s of calculation. Ask for a shorter time or fewer details"))
        elif (folder / f"{NAME}.bin").stat().st_size > MOST_BYTES:
            why.append(("WAVEFORM_LIMIT", "The waveforms reached the largest size that is stored, 1 GB. Record fewer signals or ask for a shorter time"))
        return not why

    result = transient(model, folder, progress=progress, name=NAME)
    if why:
        code, message = why[0]
        result["diagnostics"].append({"code": code, "message": message, "severity": "warning", "element_ref": {"element_type": "solver", "element_id": result["model_id"], "field": "stop_s"}})
    if result["waveforms"]:
        found = meters.over_time(_parts(model), WaveformReader(folder / NAME))
        if found:
            result["values"] = (result.get("values") or {}) | {"instruments": found}
    return result


def _parts(model):
    return [make_part(p) for p in compile_model(model)["parts"]]


# ---- looking into stored waveforms -------------------------------------------------------------------------------------------------------


def view(folder, labels, points=1000, start_s=None, stop_s=None):
    """The reduced view of several signals: every spike stays visible, and a line goes on to the edges of the range. [{"label", "t", "y"}]"""
    reader = WaveformReader(Path(folder) / NAME)
    return [{"label": name, "t": rows[:, 0].tolist(), "y": rows[:, 1].tolist()} for name in labels for rows in [reader.view(name, points, start_s, stop_s, beyond=True)]]


def _crossings(t, y, goal):
    """What a rise time is made of: the first value of the step and the times at 10 and 90 percent of it."""
    first = float(y[0])
    z = (y - first) / (goal - first)
    return {"first": first, "start_s": float(t[0]), "ten_s": crossing_time(t, z, 0.1), "ninety_s": crossing_time(t, z, 0.9)}


def readings(folder, labels, start_s=None, stop_s=None, band=0.02, final=None, moments=()):
    """What a user reads off a signal, from the raw rows of the range: [{"label", "rows", "summary", "step", "at"}].

    `step` takes the first row of the range as the start of the step and its last value, or `final`, as the end. It is None for a signal
    that comes back to where it began: an overshoot of a hundred times the step would say nothing. Without a row in the range all
    readings are None. `at` holds {"t", "before", "after"} for each of the `moments`, wherever they are in the run.
    """
    reader, out = WaveformReader(Path(folder) / NAME), []
    for name in labels:
        t, y = reader.read(columns=[0, reader.column(name)]).T
        first = 0 if start_s is None else int(np.searchsorted(t, start_s, "left"))
        last = len(t) if stop_s is None else int(np.searchsorted(t, stop_s, "right"))
        part = t[first:last], y[first:last]
        some = last > first
        goal = final if final is not None else y[last - 1] if some else 0.0
        steps = some and abs(goal - y[first]) > SMALLEST_STEP * np.ptp(part[1])
        cursors = [(moment, value_at(t, y, moment) if len(t) else None) for moment in moments]
        out.append({"label": name, "rows": max(0, last - first), "summary": summary(*part) | {"effective": effective(*part)} if some else None,
                    "step": step_info(*part, final=final, band=band) | _crossings(*part, goal) if steps else None,
                    "at": [{"t": moment, "before": v and v[0], "after": v and v[1]} for moment, v in cursors]})
    return out


def rows(folder, first, count):
    """Raw rows from number `first`, unchanged: (rows, number of all rows)."""
    reader = WaveformReader(Path(folder) / NAME)
    starts, out = np.cumsum([0] + [c["rows"] for c in reader.header["chunks"]]), []
    for k in range(len(reader.header["chunks"])):
        a, b = max(first, int(starts[k])), min(first + count, int(starts[k + 1]))
        if a < b:
            out += reader.chunk(k)[a - int(starts[k]):b - int(starts[k])].tolist()
    return out, reader.header["rows"]


def _text(value):
    if isinstance(value, dict):
        return f"{_text(value['value'])} {value['unit']}"
    if isinstance(value, list):
        return "[" + ("; " if any(isinstance(v, list) for v in value) else " ").join(_text(v).strip("[]") if isinstance(v, list) else _text(v) for v in value) + "]"
    return ("yes" if value else "no") if isinstance(value, bool) else f"{value:.10g}" if isinstance(value, float) else str(value)


def blocks(model):
    """The drawing in words: every block with its equation, its fields and what feeds its inputs."""
    from .base import REGISTRY
    out = []
    for system in sorted(model["systems"], key=lambda s: s["id"] != model["root_system"]):
        place = "" if system["id"] == model["root_system"] else system["id"] + "/"
        feeds = {}
        for line in system.get("lines", []):
            for end in line["to"]:
                feeds.setdefault(end["element"], []).append((end["port"], line["from"]))
        for e in system["elements"]:
            cls = REGISTRY.get(e["type"])
            rows_, given = sorted(feeds.get(e["id"], [])), e.get("parameters", {})
            # In the order of the catalogue: a stored model has its fields in another order than the file.
            fields = [*(k for k in (cls.P if cls else ()) if k in given), *sorted(k for k in given if not cls or k not in cls.P)]
            out.append({"id": place + e["id"], "title": cls.title if cls else e["type"], "equation": getattr(cls, "equation", "") or "",
                        "values": ", ".join(f"{k.replace('_', ' ')} = {_text(v)}" for k, v in ((k, given[k]) for k in fields)),
                        "fed_by": ", ".join((f"{port} from " if len(rows_) > 1 else "") + f"{f['element']}{'' if f['port'] == 'out' else '.' + f['port']}" for port, f in rows_)})
    return out


def parse_goals(texts):
    """{"position": 1.0} from ["position=1"], as a terminal or an address gives it."""
    out = {}
    for text in texts or []:
        label, given, value = text.rpartition("=")
        try:
            out[label] = float(value)
        except ValueError:
            given = ""
        if not given or not label or not np.isfinite(out[label]):
            raise ValueError(f"{text!r} is no goal; write SIGNAL=VALUE, for example position=1")
    return out


def record(model, result, folder, goals=None, band=0.02):
    """Everything that a report of one run shows, all of it read from the run: {"blocks", "signals", "curves", "band"}.

    `goals` gives the value that a signal goes to, for runs that end before it is at rest.
    """
    goals, reader = goals or {}, None
    if result["waveforms"]:
        reader = WaveformReader(Path(folder) / NAME)
        unknown = [name for name in goals if name not in reader.labels]
        if unknown:
            raise WaveformError(f"No signal {unknown[0]!r}; the run recorded {', '.join(reader.labels)}")
    signals = []
    for s in reader.header["signals"] if reader and reader.header["rows"] else []:
        found = readings(folder, [s["label"]], band=band, final=goals.get(s["label"]))[0]
        signals.append({"label": s["label"], "unit": s["unit"], "goal": goals.get(s["label"]), "summary": found["summary"], "step": found["step"], "rows": found["rows"]})
    # The equation with its signs and its order is in the working; the class knows only the general form.
    used = {row["element"].partition("/")[2]: row["equation"] for row in result["working"] if "element" in row}
    drawing = [b | {"equation": used.get(b["id"], b["equation"])} for b in blocks(model)]
    return {"blocks": drawing, "signals": signals, "curves": view(folder, [s["label"] for s in signals], 400), "band": band,
            "parameters": [{"name": p["name"], "value": _text(p["value"]), "unit": p.get("unit", ""), "description": p.get("description", "")} for p in model.get("parameters", [])]}


def differences(a, b, most=20):
    """Where two stored runs differ: [{"where", "stored", "now"}]. Empty when every number is the same."""
    one, two = WaveformReader(Path(a) / NAME), WaveformReader(Path(b) / NAME)
    if one.labels != two.labels or one.header["rows"] != two.header["rows"]:
        return [{"where": "signals and rows", "stored": f"{len(one.labels)} signals, {one.header['rows']} rows", "now": f"{len(two.labels)} signals, {two.header['rows']} rows"}]
    out = []
    for k in range(len(one.header["chunks"])):
        x, y = one.chunk(k), two.chunk(k)
        for row, column in np.argwhere(x != y)[: most - len(out)]:
            name = "time" if column == 0 else one.labels[column - 1]
            out.append({"where": f"{name} at {x[row, 0]:.9g} s", "stored": float(x[row, column]), "now": float(y[row, column])})
        if len(out) >= most:
            break
    return out


__all__ = ["ENGINE", "NAME", "CircuitError", "WaveformError", "bill_of_materials", "blocks", "check_circuit", "check_document", "differences", "element_ports", "empty_document", "find", "input_hash", "STUDIES", "parse_goals", "readings", "record", "refusals", "rows", "run_circuit", "validate_document", "view"]
