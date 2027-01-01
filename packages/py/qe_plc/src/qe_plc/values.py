"""Types and values of PLC programs: which types exist, which widen without loss, which convert, and start values.

A type is a name ("INT") or one of {"string": n}, {"array": [[low, high], ...], "of": type},
{"enumeration": KEY}, {"structure": KEY}, {"block": KEY, "library": id}, {"unit": KEY}.
"""
from __future__ import annotations

import math
import struct
from itertools import product

from qe_core.automation.types import (
    BITS,
    INTEGERS,
    MAX_ELEMENTS,
    RANGES,
    REALS,
    SAFE_INTEGER,
    SIGNED,
    UNSIGNED,
    elementary_fault,
    integer,
)

SCALARS = frozenset(RANGES) | REALS | {"BOOL"}
WIDTH = {**SIGNED, **UNSIGNED, **BITS}
# Whole numbers up to 2**24 and 2**53 are exact in binary32 and binary64 (IEEE 754 precision p = 24 and 53).
EXACT = {"REAL": 2**24, "LREAL": 2**53}
ORDER = ("SINT", "USINT", "INT", "UINT", "DINT", "UDINT", "LINT", "ULINT", "REAL", "LREAL")
BIT_ORDER = ("BYTE", "WORD", "DWORD", "LWORD")


def text(kind) -> str:
    """The type as a reader knows it."""
    if isinstance(kind, str):
        return kind
    if "string" in kind:
        return f"STRING[{kind['string']}]"
    if "array" in kind:
        return "ARRAY[" + ", ".join(f"{low}..{high}" for low, high in kind["array"]) + "] OF " + text(kind["of"])
    return next(str(kind[k]) for k in ("enumeration", "structure", "block", "unit") if k in kind)


def is_string(kind):
    return isinstance(kind, dict) and "string" in kind


def is_enumeration(kind):
    return isinstance(kind, dict) and "enumeration" in kind


def is_block(kind):
    return isinstance(kind, dict) and ("block" in kind or "unit" in kind)


def widens(source, target) -> bool:
    """True when every value of `source` is a value of `target`, so no conversion can lose anything."""
    if source == target:
        return True
    if is_string(source) and is_string(target):
        return source["string"] <= target["string"]
    if not isinstance(source, str) or not isinstance(target, str):
        return False
    if source in INTEGERS and target in INTEGERS:
        return RANGES[target][0] <= RANGES[source][0] and RANGES[source][1] <= RANGES[target][1]
    if source in INTEGERS and target in REALS:
        return max(-RANGES[source][0], RANGES[source][1]) <= EXACT[target]
    if source in BITS and target in BITS:
        return BITS[source] <= BITS[target]
    return (source, target) == ("REAL", "LREAL")


def common(left, right):
    """The smallest type that holds every value of both, or None."""
    if is_string(left) and is_string(right):
        return left if left["string"] >= right["string"] else right
    if left == right:
        return left
    return next((t for t in (*ORDER, *BIT_ORDER) if widens(left, t) and widens(right, t)), None)


def converts(source, target) -> bool:
    """Conversions that a program may ask for by name (SOURCE_TO_TARGET)."""
    return isinstance(source, str) and isinstance(target, str) and source != target and {source, target} <= SCALARS


def portable(value):
    """JSON value that a browser reads without loss: a larger whole number becomes a decimal string."""
    if isinstance(value, dict):
        return {k: portable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [portable(v) for v in value]
    return str(value) if type(value) is int and abs(value) > SAFE_INTEGER else value


def start(kind, types):
    """The value of a variable without an initial value: zero, FALSE, empty text or the first name."""
    if isinstance(kind, str):
        return False if kind == "BOOL" else 0.0 if kind in REALS else 0
    if "string" in kind:
        return ""
    if "array" in kind:
        return [start(kind["of"], types) for _ in range(size(kind))]
    if "enumeration" in kind:
        return types[kind["enumeration"]]["initial"]
    if "structure" in kind:
        return {f["key"]: copy(f["initial"]) for f in types[kind["structure"]]["fields"]}
    return None


def copy(value):
    """A structure or array is a value: storing it copies it."""
    if isinstance(value, list):
        return [copy(v) for v in value]
    if isinstance(value, dict):
        return {k: copy(v) for k, v in value.items()}
    return value


def size(kind):
    return math.prod(high - low + 1 for low, high in kind["array"])


def labels(kind):
    """The indices of an array as the program writes them, in the order in which it is stored: "1, 2"."""
    return [", ".join(map(str, index)) for index in product(*(range(low, high + 1) for low, high in kind["array"]))]


def fits(value, kind, types) -> bool:
    """True when `value` is a complete value of the type."""
    if isinstance(kind, str):
        if kind in REALS:
            return isinstance(value, float) and elementary_fault(value, kind) is None
        if kind == "BOOL":
            return isinstance(value, bool)
        return type(value) is int and RANGES[kind][0] <= value <= RANGES[kind][1]
    if "string" in kind:
        return isinstance(value, str) and len(value) <= kind["string"]
    if "array" in kind:
        return isinstance(value, list) and len(value) == size(kind) <= MAX_ELEMENTS and all(fits(v, kind["of"], types) for v in value)
    if "enumeration" in kind:
        return isinstance(value, str) and value in types[kind["enumeration"]]["values"]
    if "structure" in kind:
        fields = types[kind["structure"]]["fields"]
        return isinstance(value, dict) and set(value) == {f["key"] for f in fields} and all(fits(value[f["key"]], f["type"], types) for f in fields)
    return value is None


def held(value, kind, types) -> bool:
    """True when a variable of this type can hold exactly this value: `fits`, and each REAL is a single precision number."""
    if not fits(value, kind, types):
        return False
    if isinstance(kind, dict) and "array" in kind:
        return all(held(v, kind["of"], types) for v in value)
    if isinstance(kind, dict) and "structure" in kind:
        return all(held(value[f["key"]], f["type"], types) for f in types[kind["structure"]]["fields"])
    return kind != "REAL" or round32(value) == value


def round32(value: float) -> float:
    """Nearest IEEE 754 binary32 value; infinity when the value is beyond its range."""
    try:
        return struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def elements(kind, types, units=None, known=None) -> int:
    """How many single values a variable of this type holds, with everything inside its function blocks."""
    if not isinstance(kind, dict) or "string" in kind or "enumeration" in kind or "block" in kind:
        return 1
    if "array" in kind:
        return size(kind) * elements(kind["of"], types, units, known)
    known = {} if known is None else known
    key = next(iter(kind.items()))
    if key not in known:
        if "structure" in kind:
            parts = [f["type"] for f in types[kind["structure"]]["fields"]]
        else:
            parts = [v["type"] for v in units[kind["unit"]]["variables"] if v["section"] != "in_out"]
        known[key] = sum(elements(p, types, units, known) for p in parts)
    return known[key]


def given(value, kind, types):
    """A value as projects store it (CC-22), as a complete value of the engine, or None when it does not fit the type.
    A structure may leave out fields, and a large whole number may be a decimal string."""
    if isinstance(kind, dict) and "array" in kind:
        if not isinstance(value, list) or len(value) != size(kind):
            return None
        found = [given(v, kind["of"], types) for v in value]
        return None if any(v is None for v in found) else found
    if isinstance(kind, dict) and "structure" in kind:
        fields = {f["key"]: f["type"] for f in types[kind["structure"]]["fields"]}
        if not isinstance(value, dict) or not {str(k).upper() for k in value} <= set(fields):
            return None
        found = {k.upper(): given(v, fields[k.upper()], types) for k, v in value.items()}
        return None if any(v is None for v in found.values()) else start(kind, types) | found
    if isinstance(kind, dict) and "enumeration" in kind:
        return next((v for v in types[kind["enumeration"]]["values"] if isinstance(value, str) and v.upper() == value.upper()), None)
    if isinstance(kind, dict):
        return value if "string" in kind and isinstance(value, str) and len(value) <= kind["string"] else None
    if elementary_fault(value, kind) is not None:
        return None
    if kind in REALS:
        return round32(float(value)) if kind == "REAL" else float(value)
    return integer(value, kind) if kind in RANGES else value


def store(container, key, value):
    """Write a value where it lives. An array or structure keeps its place in memory and gets new contents, so
    a reference to one of its parts stays valid."""
    if isinstance(value, dict):
        for name, part in value.items():
            store(container[key], name, part)
    elif isinstance(value, list):
        for i, part in enumerate(value):
            store(container[key], i, part)
    else:
        container[key] = value
