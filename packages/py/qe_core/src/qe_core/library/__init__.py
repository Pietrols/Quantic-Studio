"""Shipped equipment types (WP-3.42). Every number has a source, and a project only ever gets a copy.

A library file says for which frequency its reactances hold. type_for() converts them to the frequency of a grid:
X = 2 pi f L and B = 2 pi f C, so both go up in proportion. Resistance and the uk of a transformer stay.
"""
import json
from functools import lru_cache
from pathlib import Path

from qe_core.validation import contract_root, diagnostic, validate

PROPORTIONAL = ("x_ohm_per_km", "b_us_per_km", "x0_ohm_per_km", "b0_us_per_km")


def library_root() -> Path:
    return contract_root().parent / "libraries" / "power"


def validate_library(library):
    """Schema first, then every entry as a type of the network contract."""
    from qe_core.power import validate_network_v1

    errors = validate(library, "power/type-library")
    if errors:
        return errors
    names, known = [entry["id"] for entry in library["types"]], library["library_id"]
    errors = [diagnostic("DUPLICATE_ID", f"{name} is in the library twice", "library", known, "types") for name in sorted({n for n in names if names.count(n) > 1})]
    kinds = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")
    if errors:
        return errors
    types = {}
    for entry in library["types"]:
        types.setdefault(entry["group"], []).append({"id": entry["id"], "name": entry["name"], **entry["data"]})
    grid = {"id": "library-grid", "name": "g", "frequency_hz": library["frequency_hz"]}
    place = {"id": "library-place", "name": "t", "grid_id": "library-grid", "nominal_kv": 1, "phase_technology": "ABC", "usage": "busbar"}
    return validate_network_v1({"schema_version": "1.1.0", "network_id": known, "types": types, "grids": [grid], "terminals": [place], **{k: [] for k in kinds}})


@lru_cache(maxsize=4)
def _load(root):
    found = {}
    for path in sorted(Path(root).glob("*.json")):
        library = json.loads(path.read_text(encoding="utf-8"))
        errors = validate_library(library)
        if errors:
            raise ValueError(f"{path.name}: {errors[0].message}")
        if library["library_id"] in found:
            raise ValueError(f"{path.name}: library {library['library_id']} exists twice")
        found[library["library_id"]] = library
    return found


def libraries(root=None):
    """All shipped libraries by id. A file that breaks a rule stops the call; it is never skipped in silence."""
    return _load(str(root or library_root()))


def type_for(library, entry, frequency_hz):
    """The entry as a type row of a network at this frequency, with its source in the description."""
    scale = frequency_hz / library["frequency_hz"]
    data = {k: v * scale if k in PROPORTIONAL else v for k, v in entry["data"].items()}
    text = f"{library['source']}. {entry['source']}." + (f" {entry['note']}" if entry["note"] else "")
    if scale != 1 and any(k in entry["data"] for k in PROPORTIONAL):
        text += f" Reactance and susceptance converted from {library['frequency_hz']} to {frequency_hz} Hz."
    return {"id": entry["id"], "name": entry["name"], "description": text, **data}


__all__ = ["libraries", "library_root", "type_for", "validate_library"]
