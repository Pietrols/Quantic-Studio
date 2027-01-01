"""The form of ladder programs (CC-25): what a schema cannot say about rungs. Running them is the work of qe_plc."""
from __future__ import annotations

from qe_core.validation import diagnostic

MAX_ELEMENTS, MAX_DEPTH = 200, 16  # of one rung (our choice)
GROUPS = ("series", "parallel")


def elements(rung):
    """Every element of a rung that has an ID, in the order of execution: first the condition, then the outputs."""
    def inside(node):
        for group in GROUPS:
            if group in node:
                for part in node[group]:
                    yield from inside(part)
                return
        yield node

    yield from inside(rung["condition"])
    yield from rung["outputs"]


def depth(node) -> int:
    """How many series and parallel groups lie inside each other."""
    parts = next((node[group] for group in GROUPS if group in node), None)
    return 0 if parts is None else 1 + max(map(depth, parts), default=0)


def check_rungs(unit):
    """Diagnostics of the sizes of a ladder body."""
    for rung in unit["body"]["rungs"]:
        count, deep = sum(1 for _ in elements(rung)), depth(rung["condition"])
        if count > MAX_ELEMENTS:
            yield diagnostic("RUNG_LIMIT", f"The rung has {count} elements, at most {MAX_ELEMENTS} are allowed. Split it", "rungs", rung["id"], "condition")
        if deep > MAX_DEPTH:
            yield diagnostic("RUNG_LIMIT", f"Series and parallel are {deep} deep, at most {MAX_DEPTH} are allowed", "rungs", rung["id"], "condition")
