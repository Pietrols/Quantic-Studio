"""What the public functions take. A value of the wrong kind becomes a fault that names it, and never an exception of Python."""
from __future__ import annotations

import functools
import inspect
import math
import numbers

import numpy as np

from .errors import CircuitError


def number(value, finite=True):
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.item()
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, numbers.Real):
        return None
    value = float(value)
    return value if math.isfinite(value) or not finite else None


def whole(value):
    value = number(value)
    return int(value) if value is not None and value == int(value) else None


def array(value, kind=float):
    if isinstance(value, (str, bytes, dict)) or value is None:
        return None
    out = np.asarray(value)
    if out.dtype.kind not in ("biufc" if kind is complex else "biuf"):      # texts, objects and numbers beyond the range are none of these
        out = np.asarray(value, dtype=kind) if out.dtype == object and all(isinstance(v, numbers.Real) for v in out.ravel()) else None
    return None if out is None or not np.isfinite(out).all() else out.astype(kind)


KINDS = {
    "number": (number, "a finite real number"),
    "time": (lambda v: number(v, False), "a real number"),
    "whole": (whole, "a whole number"),
    "reals": (array, "a matrix or list of finite real numbers"),
    "roots": (lambda v: array(v, complex), "a list of finite numbers"),
    "text": (lambda v: v if isinstance(v, str) else None, "a text"),
}


def checked(area):
    """`takes = checked(area)` gives a decorator: @takes(name=kind) reads the arguments before the function calculates with them.

    None is allowed where it is the default. What still divides by zero or leaves the range of numbers inside is told as such."""
    def fault(message, code, name="$"):
        raise CircuitError(code, message, area, name, area) from None

    def takes(**kinds):
        def wrap(function):
            signature = inspect.signature(function)

            @functools.wraps(function)
            def run(*args, **named):
                given = signature.bind(*args, **named)
                for name, kind in kinds.items():
                    if name not in given.arguments or (given.arguments[name] is None and signature.parameters[name].default is None):
                        continue
                    read, text = KINDS[kind]
                    try:
                        value = read(given.arguments[name])
                    except (ValueError, TypeError, OverflowError):
                        value = None
                    if value is None:
                        fault(f"{function.__name__}: {name} must be {text}", "ARGUMENT", name)
                    given.arguments[name] = value
                try:
                    return function(*given.args, **given.kwargs)
                except ZeroDivisionError:
                    fault(f"{function.__name__} divides by zero with these values", "NOT_COMPUTABLE")
                except (OverflowError, np.linalg.LinAlgError) as exc:
                    fault(f"{function.__name__} cannot be computed with these values: {exc}", "NOT_COMPUTABLE")
            return run
        return wrap
    return takes
