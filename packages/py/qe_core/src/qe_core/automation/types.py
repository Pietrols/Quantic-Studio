"""Elementary types of the automation contracts and the check that a stored value fits its type.

Signed integers are two's complement (Bolton, Programmable Logic Controllers, 6th ed, 2015, pp. 69
to 71 and 76): n bits hold -2**(n-1) to 2**(n-1) - 1. Unsigned integers and bit strings hold 0 to
2**n - 1. REAL and LREAL are IEEE 754 binary32 and binary64. TIME is whole milliseconds in 32 bits,
the declared range of CC-6.
"""
from __future__ import annotations

import math
import re
import struct

SIGNED = {"SINT": 8, "INT": 16, "DINT": 32, "LINT": 64}
UNSIGNED = {"USINT": 8, "UINT": 16, "UDINT": 32, "ULINT": 64}
BITS = {"BYTE": 8, "WORD": 16, "DWORD": 32, "LWORD": 64}
RANGES = {n: (-(2 ** (b - 1)), 2 ** (b - 1) - 1) for n, b in SIGNED.items()}
RANGES |= {n: (0, 2**b - 1) for n, b in {**UNSIGNED, **BITS}.items()}
RANGES["TIME"] = (-(2**31), 2**31 - 1)
INTEGERS = frozenset(SIGNED) | frozenset(UNSIGNED)
REALS = frozenset({"REAL", "LREAL"})
NUMERIC = INTEGERS | REALS
ELEMENTARY = frozenset(RANGES) | REALS | {"BOOL", "STRING"}
STRING_LENGTH = 80  # characters when a declaration names no length (declared choice)
MAX_ELEMENTS = 65536
MAX_TYPE_NESTING = 32
SAFE_INTEGER = 2**53 - 1  # the largest integer a JSON reader using binary64 keeps exactly
_DECIMAL = re.compile(r"-?(0|[1-9][0-9]{0,19})")


def fits_real(value) -> bool:
    """True when the value is finite after rounding to binary32."""
    try:
        return math.isfinite(struct.unpack("<f", struct.pack("<f", value))[0])
    except (OverflowError, struct.error):
        return False


def integer(value, name):
    """The integer that a stored value stands for, or None if it is not a valid `name`."""
    if isinstance(value, str) and name in ("LINT", "ULINT", "LWORD") and _DECIMAL.fullmatch(value):
        number = int(value)
    elif isinstance(value, int) and not isinstance(value, bool) and abs(value) <= SAFE_INTEGER:
        number = value
    else:
        return None
    low, high = RANGES[name]
    return number if low <= number <= high else None


def elementary_fault(value, name, length=STRING_LENGTH):
    """Why a stored value is not a valid value of an elementary type, or None."""
    if name == "BOOL":
        return None if isinstance(value, bool) else "must be true or false"
    if name in RANGES:
        if integer(value, name) is not None:
            return None
        low, high = RANGES[name]
        extra = " (as a decimal string beyond 9007199254740991)" if high > SAFE_INTEGER else ""
        return f"must be a whole number from {low} to {high}{extra}"
    if name in REALS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "must be a number"
        try:
            finite = math.isfinite(float(value))
        except OverflowError:
            finite = False
        return None if finite and (name == "LREAL" or fits_real(float(value))) else f"is outside the range of {name}"
    if name == "STRING":
        if not isinstance(value, str):
            return "must be a text"
        return None if len(value) <= length else f"is longer than {length} characters"
    raise ValueError(f"{name} is not an elementary type")
