"""Functions of the library quantic-iec-1.0. Rules and sources: docs/specs/instruction-library-1.0.md.

`result_type` gives the type of a call with exactly these argument types, or None. `evaluate` calculates. A value that
the function does not have raises FunctionFault with its code; nothing is replaced by a substitute.
"""
from __future__ import annotations

import math

from qe_core.automation.types import BITS, INTEGERS, RANGES, REALS, SIGNED

from ..values import WIDTH, is_block, is_string, round32

LONGEST = 1024  # characters in a text
# Names of the arguments. "..." stands for more arguments like the last one.
PARAMETERS = {
    "MAX": ("IN1", "IN2", "..."), "MIN": ("IN1", "IN2", "..."), "LIMIT": ("MN", "IN", "MX"), "SEL": ("G", "IN0", "IN1"), "MUX": ("K", "IN0", "IN1", "..."),
    "ABS": ("IN",), "SQRT": ("IN",), "LN": ("IN",), "LOG": ("IN",), "EXP": ("IN",), "SIN": ("IN",), "COS": ("IN",), "TAN": ("IN",),
    "ASIN": ("IN",), "ACOS": ("IN",), "ATAN": ("IN",), "EXPT": ("IN1", "IN2"), "TRUNC": ("IN",),
    "SHL": ("IN", "N"), "SHR": ("IN", "N"), "ROL": ("IN", "N"), "ROR": ("IN", "N"),
    "LEN": ("IN",), "LEFT": ("IN", "L"), "RIGHT": ("IN", "L"), "MID": ("IN", "L", "P"), "CONCAT": ("IN1", "IN2", "..."),
    "INSERT": ("IN1", "IN2", "P"), "DELETE": ("IN", "L", "P"), "REPLACE": ("IN1", "IN2", "L", "P"), "FIND": ("IN1", "IN2"),
}
REAL_FUNCTIONS = {"SQRT": math.sqrt, "LN": math.log, "LOG": math.log10, "EXP": math.exp, "SIN": math.sin, "COS": math.cos, "TAN": math.tan,
                  "ASIN": math.asin, "ACOS": math.acos, "ATAN": math.atan}
SHIFTS = ("SHL", "SHR", "ROL", "ROR")
TEXTS = {"LEFT": 1, "RIGHT": 1, "MID": 1, "DELETE": 1, "INSERT": 2, "REPLACE": 2, "FIND": 2, "LEN": 1}  # how many arguments are texts


class FunctionFault(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def names(name, count):
    """Argument names of a call with `count` arguments, or None when the function does not take that many."""
    found = list(PARAMETERS[name])
    if found[-1] == "...":
        last = found[-2]
        stem, first = last.rstrip("0123456789"), int(last[len(last.rstrip("0123456789")):])
        found = found[:-1] + [f"{stem}{first + i}" for i in range(1, count - len(found) + 2)]
    return found if len(found) == count else None


def result_type(name, kinds):
    if name not in PARAMETERS or names(name, len(kinds)) is None:
        return None
    first, rest = kinds[0], kinds[1:]
    plain = first if isinstance(first, str) else ""
    number = plain in INTEGERS or plain in REALS
    whole = [isinstance(k, str) and k in INTEGERS for k in kinds]
    if name in ("MAX", "MIN", "LIMIT"):
        return first if (number or plain == "TIME") and all(k == first for k in rest) else None
    if name in ("SEL", "MUX"):
        good = plain == "BOOL" if name == "SEL" else whole[0]
        return rest[0] if good and not is_block(rest[0]) and all(k == rest[0] for k in rest) else None
    if name == "ABS":
        return first if plain in SIGNED or plain in REALS else None
    if name in REAL_FUNCTIONS or name == "EXPT":
        return first if plain in REALS and all(k == first for k in rest) else None
    if name == "TRUNC":
        return "DINT" if plain in REALS else None
    if name in SHIFTS:
        return first if plain in BITS and whole[1] else None
    if name == "CONCAT":
        return {"string": min(LONGEST, sum(k["string"] for k in kinds))} if all(map(is_string, kinds)) else None
    texts = TEXTS[name]
    if not all(map(is_string, kinds[:texts])) or not all(whole[texts:]):
        return None
    if name in ("LEN", "FIND"):
        return "INT"
    return {"string": min(LONGEST, sum(k["string"] for k in kinds[:texts]))}


def _position(value, low, high, what):
    if not low <= value <= high:
        raise FunctionFault("TEXT_POSITION", f"{what} {value} is outside {low}..{high}")
    return value


def _text(name, values):
    if name == "CONCAT":
        return "".join(values)
    text = values[0]
    if name == "LEN":
        return len(text)
    if name == "FIND":
        return text.find(values[1]) + 1 if values[1] else 0
    if name == "INSERT":
        at = _position(values[2], 0, len(text), "Position P")
        return text[:at] + values[1] + text[at:]
    length = _position(values[2] if name == "REPLACE" else values[1], 0, 2**63, "Length L")
    if name == "LEFT":
        return text[:length]
    if name == "RIGHT":
        return text[max(0, len(text) - length):]
    at = _position(values[-1], 1, max(len(text), 1), "Position P") - 1
    if name == "MID":
        return text[at:at + length]
    return text[:at] + (values[1] if name == "REPLACE" else "") + text[at + length:]


def _bits(name, value, count, width):
    if count < 0:
        raise FunctionFault("SHIFT_COUNT", f"A shift by {count} places is not defined")
    mask = 2**width - 1
    if name == "SHL":
        return value << count & mask if count < width else 0
    if name == "SHR":
        return value >> count if count < width else 0
    count %= width
    if name == "ROR":
        count = (width - count) % width
    return (value << count | value >> (width - count)) & mask


def evaluate(name, values, kinds, result):
    """The value of a call. The types have been checked before."""
    if name == "MAX":
        return max(values)
    if name == "MIN":
        return min(values)
    if name == "LIMIT":
        return min(max(values[1], values[0]), values[2])
    if name == "SEL":
        return values[2] if values[0] else values[1]
    if name == "MUX":
        if not 0 <= values[0] < len(values) - 1:
            raise FunctionFault("INDEX_RANGE", f"K = {values[0]} is outside 0..{len(values) - 2}")
        return values[1 + values[0]]
    if name in SHIFTS:
        return _bits(name, *values, WIDTH[kinds[0]])
    if name in TEXTS or name == "CONCAT":
        found = _text(name, values)
        if isinstance(found, str) and len(found) > LONGEST:
            raise FunctionFault("STRING_LENGTH", f"The text is longer than {LONGEST} characters")
        return found
    if name == "ABS" and result in INTEGERS or name == "TRUNC":
        found = abs(values[0]) if name == "ABS" else math.trunc(values[0])
        if not RANGES[result][0] <= found <= RANGES[result][1]:
            raise FunctionFault("INT_OVERFLOW" if name == "ABS" else "CONVERSION_RANGE", f"{found} is outside {result}")
        return found
    try:
        found = abs(values[0]) if name == "ABS" else values[0] ** values[1] if name == "EXPT" else REAL_FUNCTIONS[name](values[0])
    except (ValueError, OverflowError, ZeroDivisionError):
        found = math.nan
    if not isinstance(found, complex):
        found = round32(found) if result == "REAL" and math.isfinite(found) else found
        if math.isfinite(found):
            return found
    raise FunctionFault("REAL_RANGE", f"{name} has no finite {result} result for this value")
