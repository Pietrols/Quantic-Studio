"""Values that a controller keeps when it is switched off (docs/specs/controller-restart.md).

A program variable marked `retain` is kept with everything inside it: a timer with its state, a function block with all its variables. Inside a
block that is not marked, its own variables marked `retain` are kept. Kept values are rows with a path of names, so that a changed program
can take what still fits:

    {"path": "Pumps[2].Hours", "type": "DINT", "value": 5}
    {"path": "Delay", "type": "TON", "state": {...}}
"""
from __future__ import annotations

from . import values as T
from .ir.machine import DamagedState, Frame, Machine, _block_state, _load_block

VERSION = "1.0.0"


def slots(machine: Machine, frame: Frame | None = None, whole=False):
    """Every kept place of a program in the order of its variables: (path, type, container, key). A container is a dict or a list."""
    frame = machine.frame if frame is None else frame
    for key, value in frame.values.items():
        row = frame.code.rows[key]
        if row["constant"] or row["section"] == "temporary":
            continue
        kept, path, kind = whole or row["retain"], frame.path + row["name"], row["type"]
        many = isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"])
        if not many and not T.is_block(kind):
            if kept:
                yield path, kind, frame.values, key
            continue
        places = [(f"{path}[{i}]", value, n) for n, i in enumerate(T.labels(kind))] if many else [(path, frame.values, key)]
        for where, container, place in places:
            if isinstance(container[place], Frame):
                yield from slots(machine, container[place], kept)
            elif kept:
                yield where, kind["of"] if many else kind, container, place


def keep(machine: Machine) -> list:
    """The kept values of a program as rows of JSON values."""
    return [{"path": path, "type": T.text(kind)} | ({"state": _block_state(box[key])} if T.is_block(kind) else {"value": T.copy(box[key])}) for path, kind, box, key in slots(machine)]


def recall(machine: Machine, rows: list) -> list:
    """Puts kept values into a program that has its start values. Names count without capitals, as in the language.
    Returns what did not fit as (word, path): `new` has no kept value, `gone` has no place, `type` and `value` do not fit the place."""
    known, remarks = {row["path"].upper(): row for row in rows}, []
    for path, kind, box, key in slots(machine):
        row = known.pop(path.upper(), None)
        if row is None:
            remarks.append(("new", path))
        elif row["type"].upper() != T.text(kind).upper() or ("state" in row) != T.is_block(kind):
            remarks.append(("type", path))
        elif T.is_block(kind):
            try:
                _load_block(box[key], row["state"], path)
            except DamagedState:
                remarks.append(("value", path))
        elif (value := T.given(row["value"], kind, machine.types)) is None:
            remarks.append(("value", path))
        else:
            box[key] = value
    return remarks + [("gone", row["path"]) for row in known.values()]
