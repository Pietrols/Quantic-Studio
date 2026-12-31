"""Electrical rule check and bill of materials of a drawing (WP-6.25).

The compiler refuses what cannot be calculated. The rules here speak about drawings that can be calculated and are probably not
meant that way: an end that goes nowhere, a part with both ends on one net. They are warnings and stop no run.
"""
from __future__ import annotations

import csv
import io

from qe_core import Diagnostic

from .base import REGISTRY
from .compile import make_part
from .digital.simulator import Logic
from .errors import CircuitError

# Outputs that may meet others: they let go of the line, or are much weaker than an output.
LETS_GO = {"tri_state_buffer", "pull_up", "pull_down", "keypad", "logic_button", "ram", "rom", "character_display", "serial_memory", "atmega328p", "logic_pin", "distance_sensor"}
FREE_ENDS = {"ground", "connector"}
# Parts of the calculation alone: nobody buys them.
NOT_BOUGHT = {"ground", "connector", "subsystem", "voltmeter", "ammeter", "oscilloscope", "signal_generator", "power_meter", "bode_plotter", "voltage_sensor", "current_sensor", "speed_sensor", "angle_sensor", "vcvs", "vccs", "ccvs", "cccs", "controlled_voltage", "controlled_current",
              "controlled_torque", "friction", "inertia", "load_torque", "fan_load", "logic_constant", "logic_pattern", "logic_probe", "logic_to_signal", "signal_to_logic", "logic_pin", "averaged_leg"}
MAIN = ("resistance", "capacitance", "inductance", "voltage", "ratio", "dc")
FREE_PINS = {"atmega328p"}               # pins that nobody uses are normal


def _warn(code, message, element, field):
    return Diagnostic(code, message, {"element_type": "elements", "element_id": element, "field": field}, severity="warning")


def rules(ir):
    """Warnings for a compiled model. Elements are named by their path, terminals as fields."""
    out, at, members = [], {}, {}
    for node in ir["nodes"]:
        members[node["id"]] = [tuple(end) for end in node["terminals"]]
        for end in members[node["id"]]:
            at[end] = node["id"]
    drivers = {}
    for item in ir["parts"]:
        part, path, kind = make_part(item), item["path"], item["type"]
        ends = {name: at.get((path, name)) for name in part.terminals}

        def alone(name, ends=ends):
            return ends[name] is None or len(members[ends[name]]) < 2
        logic = isinstance(part, Logic)
        reads, drives, optional = (part.reads, part.drives, part.optional) if logic else ((), (), {})
        for name, domain in part.terminals.items():
            if domain == "electrical" and kind not in FREE_ENDS and alone(name):
                out.append(_warn("OPEN_TERMINAL", f"Terminal {name} is joined to nothing", path, name))
            elif domain == "digital" and name in reads and name not in optional and kind not in FREE_PINS and alone(name):
                out.append(_warn("OPEN_INPUT", f"Input {name} is joined to nothing, so its level is unknown", path, name))
            if domain == "digital" and name in drives and kind not in LETS_GO and part.p.get("output") != "open_drain" and ends[name] is not None:
                drivers.setdefault(ends[name], []).append((path, name))
        if tuple(part.terminals)[:2] == ("p", "n") and ends["p"] is not None and ends["p"] == ends["n"]:
            out.append(_warn("BOTH_ENDS_JOINED", "Both ends are on the same net, so nothing flows through this part", path, "p"))
        if kind == "ground" and alone("t"):
            out.append(_warn("OPEN_TERMINAL", "This ground is joined to nothing", path, "t"))
    for node, found in drivers.items():
        if len(found) > 1:
            names = ", ".join(f"{path.rpartition('/')[2]}.{name}" for path, name in found)
            out.append(_warn("OUTPUTS_JOINED", f"These outputs drive the same net {node.rpartition('/')[2]}: {names}. When they disagree a real part is damaged. Use parts with open drain or that can let go", found[1][0], found[1][1]))
    return out


def structure(model):
    """Faults of a circuit that the drawing alone shows: no ground, a ring of sources, a net that no current reaches."""
    from .circuit.studies import Bench
    from .digital import study as digital
    try:
        from .compile import compile_model
        ir = compile_model(model)
        if not ir["parts"] or (not ir["blocks"] and all(digital.is_logic(make_part(item)) for item in ir["parts"])):
            return []
        bench = Bench(model, mixed=True)
        # A switched circuit begins from the values of its parts, not at rest.
        bench.system.check_structure(given_start=bool(bench.system.switching))
    except CircuitError as exc:
        return [exc.diagnostic()]
    return []


# Bill of materials --------------------------------------------------------------------------------------------------------------------

_PREFIXES = ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "\u00b5"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f"))
SYMBOLS = {"ohm": "\u03a9", "farad": "F", "henry": "H", "volt": "V", "ampere": "A", "hertz": "Hz", "siemens": "S", "watt": "W"}


def engineering(value, unit=""):
    """4700, ohm: 4.7 k\u03a9. At most five digits."""
    symbol = SYMBOLS.get(unit, "" if unit == "1" else unit)
    if value == 0:
        return f"0 {symbol}".strip()
    value = float(f"{value:.5g}")            # 999.999 is written as 1 k, not as 1000
    size, prefix = next(((f, p) for f, p in _PREFIXES if abs(value) >= f * (1 - 1e-9)), _PREFIXES[-1])
    number = f"{value / size:.5g}"
    if "e" in number or symbol not in SYMBOLS.values():
        return f"{value:.5g} {symbol}".strip()
    return f"{number} {prefix}{symbol}"


def _said(value, unit):
    """A field in one line. A program or a memory content is no text for a table."""
    if isinstance(value, float):
        return engineering(value, unit) if unit != "1" else f"{value:.10g}"
    text = " ".join(str(value).split())
    return text if len(text) <= 40 else f"{len(str(value))} characters, in the model"


def _natural(name):
    head = name.rstrip("0123456789")
    return head, int(name[len(head):] or 0)


def bill(ir, elements):
    """[{"quantity", "names", "title", "value", "name", "fields"}] of a compiled model: parts with the same type, name and fields together.

    `elements` gives the drawn element for a path, for its own name such as the type of a transistor.
    """
    groups = {}
    for item in ir["parts"]:
        cls = REGISTRY[item["type"]]
        if item["type"] in NOT_BOUGHT:
            continue
        drawn = elements.get(item["path"], {})
        given = {k: item["parameters"][k] for k in cls.P if k in drawn.get("parameters", {}) and k not in ("initial", "tolerance")}
        main = next((k for k in MAIN if k in item["parameters"]), None)
        value = item["parameters"].get(main)
        text = _said(value, cls.P[main].unit) if main and value is not None else ""
        rest = {k: v for k, v in given.items() if k != main}
        tolerance = item["parameters"].get("tolerance") or 0
        key = (item["type"], drawn.get("name", ""), text, tolerance, repr(sorted(rest.items())))
        row = groups.setdefault(key, {"names": [], "title": cls.title, "type": item["type"], "value": text, "name": drawn.get("name", ""), "tolerance": tolerance,
                                      "fields": ", ".join(f"{k.replace('_', ' ')} = {_said(v, cls.P[k].unit)}" for k, v in rest.items())})
        row["names"].append(item["path"].partition("/")[2])
    order = sorted(groups.values(), key=lambda r: _natural(min(r["names"], key=_natural)))
    return [{"quantity": len(r["names"])} | r | {"names": sorted(r["names"], key=_natural)} for r in order]


def bill_csv(rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Quantity", "Names", "Part", "Value", "Tolerance", "Name of the type", "Further values"])
    for r in rows:
        # A cell that begins like a formula is text here; a spreadsheet must not calculate it.
        cells = [r["quantity"], " ".join(r["names"]), r["title"], r["value"], f"{100 * r['tolerance']:g} %" if r["tolerance"] else "", r["name"], r["fields"]]
        writer.writerow([f"'{c}" if isinstance(c, str) and c[:1] in "=+-@" and c else c for c in cells])
    return out.getvalue()


__all__ = ["bill", "bill_csv", "engineering", "rules", "structure"]
