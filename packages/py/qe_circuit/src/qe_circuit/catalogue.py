"""What an editor needs to know of the elements, read from their classes. There is no second list that could disagree with the engine."""
from __future__ import annotations

import math

from . import library  # noqa: F401  (fills the registry)
from .base import REGISTRY, REQUIRED, Block, Element
from .circuit.instruments import INSTRUMENTS
from .digital.simulator import Logic

GROUPS = {"sources": "Signal sources", "continuous": "Signals in continuous time", "discrete": "Sampled signals", "events": "Switching and limits", "functions": "Mathematics", "ports": "Subsystems and scopes",
          "modulation": "Pulse modulation", "coupling": "Between signals and circuit", "parts": "Circuit parts", "devices": "Semiconductors and amplifiers", "switches": "Switches", "machines": "Machines and shafts", "instruments": "Instruments",
          "converters": "Drivers", "library": "Logic", "pins": "Between logic and circuit", "virtual": "Virtual parts", "part": "Microcontroller"}


def _plain(value):
    """A default as JSON. An infinite one has no number: the field then says so in words."""
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if value is None or isinstance(value, (str, int, float, bool)) else str(value)


def _field(name, spec):
    out = {"name": name, "unit": spec.unit, "kind": spec.kind, "required": spec.default is REQUIRED, "help": spec.help}
    if spec.default is not REQUIRED:
        out["default"] = _plain(spec.default)
        if isinstance(spec.default, float) and math.isinf(spec.default):
            out["default_text"] = "no limit" if spec.default > 0 else "no lower limit"
    for key in ("low", "high", "above", "below"):
        limit = getattr(spec, key)
        if limit is not None:
            out[key] = limit
    if spec.choices:
        out["choices"] = list(spec.choices)
    return out


def ports_of(cls, parameters):
    """[{id, kind}] in the order of the class: inputs, outputs, terminals. `way` is "out" for a terminal that only drives a level."""
    given = {k: s.default for k, s in cls.P.items()} | parameters
    inputs, outputs, terminals = cls.ports(given)
    gives = _gives(cls, given)
    return [*({"id": n, "kind": "input"} for n in inputs), *({"id": n, "kind": "output"} for n in outputs), *({"id": n, "kind": k} | ({"way": "out"} if n in gives else {}) for n, k in dict(terminals).items())]


def _gives(cls, given):
    """Terminals of a logic part that only drive: a drawing puts them on the right."""
    if not issubclass(cls, Logic):
        return set()
    try:
        part = cls("drawing", given)
    except (TypeError, ValueError, KeyError, AttributeError):      # a field is still missing or wrong
        part = cls
    return set(part.drives) - set(part.reads)


def catalogue():
    rows = []
    for name, cls in sorted(REGISTRY.items()):
        group = "instruments" if name in INSTRUMENTS else cls.__module__.rpartition(".")[2]
        try:
            ports = ports_of(cls, {})
        except (TypeError, ValueError, KeyError):          # the ports follow from a field that has no default
            ports = []
        rows.append({"type": name, "title": cls.title or name, "group": GROUPS.get(group, "Other"), "signal": issubclass(cls, Block), "ports": ports,
                     "shaped": cls.ports.__func__ is not Element.ports.__func__, "fields": [_field(k, s) for k, s in cls.P.items()],
                     "equation": getattr(cls, "equation", "") or "", "fidelity": cls.fidelity or ""} | ({"typical": cls.typical} if getattr(cls, "typical", None) else {}))
    order = list(GROUPS.values())
    return sorted(rows, key=lambda r: (order.index(r["group"]) if r["group"] in order else len(order), r["title"].lower()))
