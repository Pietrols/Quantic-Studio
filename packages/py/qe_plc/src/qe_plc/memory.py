"""Values that a controller keeps when it is switched off (docs/specs/controller-restart.md).

A program variable marked `retain` is kept with everything inside it: a timer with its state, a function block with all its variables. Inside a
block that is not marked, its own variables marked `retain` are kept. Kept values are rows with a path of names, so that a changed program
can take what still fits:

    {"path": "Pumps[2]", "type": "Pump"}
    {"path": "Pumps[2].Hours", "type": "DINT", "value": 5}
    {"path": "Delay", "type": "TON", "state": {...}}              the start of a timer is a time before now, so 0 or less
    {"path": "Point", "type": "Spot", "value": {"X": 2.0}, "shape": {"type": "Spot", "fields": {"X": "REAL"}}}

The first row is a function block with kept values inside. It has no value of its own, but its type decides whether the rows under it belong here:
the same names in another block mean something else. A value with a structure inside carries the types of its fields in `shape`, because a field can get
another type while the structure keeps its name.
"""
from __future__ import annotations

from qe_core.automation.types import RANGES

from . import values as T
from .ir.machine import DamagedState, Frame, Machine, _block_state, _load_block

VERSION = "1.0.0"


def shape(kind, types):
    """The type as text, or with the types of its fields when a structure is inside."""
    if isinstance(kind, dict) and "structure" in kind:
        return {"type": T.text(kind), "fields": {f["key"]: shape(f["type"], types) for f in types[kind["structure"]]["fields"]}}
    if isinstance(kind, dict) and "array" in kind and isinstance(of := shape(kind["of"], types), dict):
        return {"type": T.text(kind), "of": of}
    return T.text(kind)


def write(value, kind, types) -> dict:
    """The fields `type`, `value` and, with a structure inside, `shape` of a row."""
    form = shape(kind, types)
    return {"type": T.text(kind), "value": T.portable(value)} | ({"shape": form} if isinstance(form, dict) else {})


def read(row, kind, now, types):
    """(value, remarks) of a kept row for a place that holds its start value `now`. What does not fit keeps its part of `now`.
    A remark is (word, path inside the value); one that holds for every element of an array is given once."""
    told = {}

    def fit(value, saved, kind, now, path):
        here = shape(kind, types)
        if isinstance(here, str):
            if not isinstance(saved, str) or saved.upper() != here.upper():
                told["type", path] = True
                return now
            found = T.given(value, kind, types)
            if found is None:
                told["value", path] = True
            return now if found is None else found
        if not isinstance(saved, dict) or str(saved.get("type")).upper() != here["type"].upper():
            told["type", path] = True
            return now
        if "of" in here:
            if not isinstance(value, list) or len(value) != len(now):
                told["value", path] = True
                return now
            return [fit(v, saved.get("of"), kind["of"], n, path + "[]") for v, n in zip(value, now)]
        if not isinstance(value, dict) or not isinstance(saved.get("fields"), dict):
            told["value", path] = True
            return now
        values, before, result = {k.upper(): v for k, v in value.items()}, {k.upper(): v for k, v in saved["fields"].items()}, {}
        for field in types[kind["structure"]]["fields"]:
            key = field["key"]
            if key in values and key in before:
                result[key] = fit(values[key], before[key], field["type"], now[key], f"{path}.{key}")
            else:
                result[key] = now[key]
                told["new", f"{path}.{key}"] = True
        for key in before:
            if key not in result:
                told["gone", f"{path}.{key}"] = True
        return result

    value = fit(row.get("value"), row.get("shape", row["type"]), kind, now, "")
    return value, list(told)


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
    """The kept values of a program as rows of JSON values. A timer still has its start on the clock of this machine."""
    return [{"path": path, "type": T.text(kind)} | ({} if box is None else {"state": _block_state(box[key])} if T.is_block(kind) else {k: v for k, v in write(box[key], kind, machine.types).items() if k != "type"}) for path, kind, box, key in slots(machine)]


def rebase(rows: list, clock: int) -> list:
    """The same rows for a clock that begins at 0 now: a timer that was started 20 ms ago has the start -20. A start that is longer ago than the
    longest TIME counts as that long ago. That changes nothing, because the elapsed time of a timer ends at its PT, which is a TIME."""
    return [row | {"state": row["state"] | {"block": row["state"]["block"] | {"start": max(row["state"]["block"]["start"] - clock, -RANGES["TIME"][1])}}} if "start" in row.get("state", {}).get("block", {}) else row for row in rows]


def count(rows: list) -> int:
    """How many values the rows hold. The row of a function block only names its type."""
    return sum(len(row) > 2 for row in rows)


def recall(machine: Machine, rows: list, clock: int) -> list:
    """Puts kept values into a program that has its start values. Names count without capitals, as in the language.
    Returns what did not fit as (word, path): `new` has no kept value, `gone` has no place, `type` and `value` do not fit the place.
    `clock` is the time of the machine now: no timer was started later. When a whole function block does not fit, only the block is named, and nothing inside it is used."""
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
                _load_block(box[key], row["state"], path, clock)
            except DamagedState:
                remarks.append(("value", path))
        else:
            box[key], found = read(row, kind, box[key], machine.types)
            remarks += [(word, path + where) for word, where in found]
    for name, row in known.items():
        if not inside(name):
            remarks.append(("gone", row["path"]))
            closed.append(name + ".")
    return remarks
