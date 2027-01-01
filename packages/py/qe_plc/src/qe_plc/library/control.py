"""Control library quantic-control: function blocks as Structured Text that a user puts into a project (docs/specs/control-library-1.0.md).

They are ordinary program units. A project keeps the copy that it has, whatever a later version of the library does.
"""
from __future__ import annotations

import json
from functools import cache
from importlib.resources import files

from qe_core.validation import Diagnostic

VERSION = "1.0.0"


@cache
def _text():
    return files(__package__).joinpath(f"control-{VERSION}.json").read_text(encoding="utf-8")


def load():
    """{library_id, version, blocks, data_types, program_units}, a copy of its own for each caller."""
    return json.loads(_text())


def changed(model):
    """Warnings for units and types that have the ID and the name of the library and are not the same any more. `model` is valid."""
    library, found = load(), []
    for kind in ("data_types", "program_units"):
        known = {row["id"]: row for row in library[kind]}
        for row in model[kind]:
            original = known.get(row["id"])
            if original is not None and row["name"] == original["name"] and row != original:
                field = next(f for f in sorted(row.keys() | original.keys()) if row.get(f) != original.get(f))
                found.append(Diagnostic("LIBRARY_CHANGED", f"{row['name']} is not the {row['name']} of the library {library['library_id']} {library['version']} any more, because it was changed here. Give your version a name of its own, or delete it and add the block from the library again",
                                        {"element_type": kind, "element_id": row["id"], "field": field}, "warning"))
    return found
