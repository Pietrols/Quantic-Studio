"""Values that a controller keeps when it is switched off (docs/specs/controller-restart.md).

A program variable marked `retain` is kept with everything inside it: a timer with its state, a function block with all its variables. Inside a
block that is not marked, its own variables marked `retain` are kept. Kept values are rows with a path of names, so that a changed program
can take what still fits:

    {"path": "Pumps[2]", "type": "Pump"}
    {"path": "Pumps[2].Hours", "type": "DINT", "value": 5}
    {"path": "Delay", "type": "TON", "state": {...}}

The first row is a function block with kept values inside. It has no value of its own, but its type decides whether the rows under it belong here:
the same names in another block mean something else.
"""
from __future__ import annotations

from . import values as T
from .ir.machine import DamagedState, Frame, Machine, _block_state, _load_block

VERSION = "1.0.0"


def slots(machine: Machine, frame: Frame | None = None, whole=False):
    """Every kept place of a program in the order of its variables: (path, type, container, key). A container is a dict or a list.
    A function block of the project comes before its own places, with the name of its type and no container."""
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
                inside = list(slots(machine, container[place], kept))
                if inside:
                    yield where, container[place].code.unit["name"], None, None
                    yield from inside
            elif kept:
                yield where, kind["of"] if many else kind, container, place


def keep(machine: Machine) -> list:
    """The kept values of a program as rows of JSON values."""
    return [{"path": path, "type": T.text(kind)} | ({} if box is None else {"state": _block_state(box[key])} if T.is_block(kind) else {"value": T.copy(box[key])}) for path, kind, box, key in slots(machine)]


def count(rows: list) -> int:
    """How many values the rows hold. The row of a function block only names its type."""
    return sum(len(row) > 2 for row in rows)


def recall(machine: Machine, rows: list) -> list:
    """Puts kept values into a program that has its start values. Names count without capitals, as in the language.
    Returns what did not fit as (word, path): `new` has no kept value, `gone` has no place, `type` and `value` do not fit the place.
    When a whole function block does not fit, only the block is named, and nothing inside it is used."""
    known, remarks, closed = {row["path"].upper(): row for row in rows}, [], []

    def inside(path):
        return any(path.upper().startswith(block) for block in closed)

    for path, kind, box, key in slots(machine):
        if inside(path):
            continue
        row = known.pop(path.upper(), None)
        if row is None or row["type"].upper() != T.text(kind).upper() or ("state" in row) != (box is not None and T.is_block(kind)) or ("value" in row) != (box is not None and not T.is_block(kind)):
            remarks.append(("new" if row is None else "type", path))
            if box is None or row is not None:
                closed.append(path.upper() + ".")
        elif box is None:
            continue
        elif T.is_block(kind):
            try:
                _load_block(box[key], row["state"], path)
            except DamagedState:
                remarks.append(("value", path))
        elif (value := T.given(row["value"], kind, machine.types)) is None:
            remarks.append(("value", path))
        else:
            box[key] = value
    for name, row in known.items():
        if not inside(name):
            remarks.append(("gone", row["path"]))
            closed.append(name + ".")
    return remarks
