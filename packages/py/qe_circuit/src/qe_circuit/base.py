"""What an element is: its fields, its ports and, for signal blocks, its equations.

Every method that computes gets the time, states and inputs as arguments and changes nothing. The engine may therefore call them
for a step that it later rejects. Only the engine stores new states, and only for an accepted step.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .errors import CircuitError

REQUIRED = object()
TRIGGERED = "trigger"      # sample time of a block that samples when its triggered subsystem runs
REGISTRY = {}


@dataclass(frozen=True)
class P:
    """A field. Values are in `unit`, an SI unit. `low` and `high` are allowed values, `above` and `below` are not."""
    default: object = REQUIRED
    unit: str = "1"
    kind: str = "real"          # real, integer, logical, vector, matrix, choice, text, lines, time, any
    low: float | None = None
    high: float | None = None
    above: float | None = None
    below: float | None = None
    choices: tuple = ()
    help: str = ""


def register(cls):
    if cls.type in REGISTRY:
        raise TypeError(f"Element type {cls.type!r} is registered twice")
    REGISTRY[cls.type] = cls
    return cls


def lookup(name, element="$"):
    if name not in REGISTRY:
        import difflib
        near = difflib.get_close_matches(name, REGISTRY, 3)
        raise CircuitError("UNKNOWN_ELEMENT", f"Unknown element type {name!r}" + (f". Similar: {', '.join(near)}" if near else ""), element, "type")
    return REGISTRY[name]


class Element:
    """Any element. `terminals` maps a physical terminal to its kind."""
    type = None
    title = ""
    P: dict = {}
    inputs: tuple = ()
    outputs: tuple = ()
    terminals: dict = {}
    output_units: dict = {}
    fidelity = None   # a sentence for the result when the element is an approximation worth naming

    def __init__(self, path, p):
        self.path, self.p = path, p
        self.inputs, self.outputs, self.terminals = type(self).ports(p)
        self.check()

    @classmethod
    def ports(cls, p):
        """(inputs, outputs, terminals). A field that shapes the ports must be a plain value, not an expression."""
        return cls.inputs, cls.outputs, cls.terminals

    def check(self):
        """Checks that involve several fields."""

    def fail(self, field, message, code="FIELD_VALUE"):
        raise CircuitError(code, message, self.path, field)


class Block(Element):
    """A signal block. x are its continuous states, d its stored state (any immutable value), u its inputs."""
    inputs = ("in",)
    outputs = ("out",)
    sampled = False        # outputs change only at sample times
    direct = None          # indices of the inputs that the output depends on at the same instant; None is all
    x0: tuple = ()
    d0 = None
    equation = ""

    def shape(self, widths):
        """Widths of the outputs from the widths of the inputs; None is not known yet. Default: the common width."""
        return [common_width(self, widths)] * len(self.outputs)

    def setup(self, widths):
        """Called once with the final input widths."""

    def out(self, t, x, d, u):
        raise NotImplementedError

    def der(self, t, x, d, u):
        return ()

    def update(self, t, x, d, u):
        """Stored state after a sample instant."""
        return d

    track = None           # track(t, x, d, u) -> stored state after an accepted instant, for blocks that remember their input
    longest_step = None    # no step may be longer than this

    crossings = None       # crossings(t, x, d, u) -> values whose change of sign must be located
    sync = None            # sync(t, x, d, u) -> None, or (x, d) when a mode or state has to change at this instant
    next_break = None      # next_break(t, d) -> time of the next planned jump

    def explain(self, t, x, d, u, y):
        """(equation, substituted, result) for the working."""
        return self.equation or f"{', '.join(self.outputs)} = {self.type}({', '.join(self.inputs)})", \
            ", ".join(f"{n} = {show(v)}" for n, v in zip(self.inputs, u, strict=True)), \
            ", ".join(f"{n} = {show(v)}" for n, v in zip(self.outputs, y, strict=True))


def common_width(block, widths):
    known = {w for w in widths if w is not None}
    wide = known - {1}
    if len(wide) > 1:
        raise CircuitError("SIGNAL_WIDTH", f"Inputs of different widths: {', '.join(map(str, sorted(wide)))}", block.path, "inputs")
    if wide:
        return wide.pop()
    return 1 if known and None not in widths else None


def show(value, digits=6):
    if isinstance(value, np.ndarray):
        return "[" + ", ".join(show(float(v), digits) for v in value.ravel()[:8]) + (", ..." if value.size > 8 else "") + "]"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(show(v, digits) for v in value[:8]) + (", ..." if len(value) > 8 else "") + "]"
    return f"{value:.{digits}g}" if isinstance(value, float) else str(value)


def resolve(cls, element, workspace, path):
    """Fields of an element as plain values, checked against the catalogue."""
    given = dict(element.get("parameters", {}))
    out = {}
    for name in given:
        if name not in cls.P:
            raise CircuitError("UNKNOWN_FIELD", f"{cls.type} has no field {name!r}; it has: {', '.join(cls.P) or 'none'}", path, name)
    for name, spec in cls.P.items():
        if name not in given:
            if spec.default is REQUIRED:
                raise CircuitError("MISSING_FIELD", f"Field {name!r} of {cls.type} has no value", path, name)
            out[name] = spec.default
            continue
        out[name] = _convert(spec, given[name], workspace, path, name)
    return out


def _convert(spec, value, workspace, path, name):
    def bad(message):
        raise CircuitError("FIELD_VALUE", f"{name}: {message}", path, name)

    if spec.kind == "lines":
        # A long text, such as a program file, as a list of its lines.
        rows = [value] if isinstance(value, str) else value
        if not isinstance(rows, list) or not rows or not all(isinstance(r, str) for r in rows):
            bad("expected text, or a list of lines")
        return "\n".join(rows)
    if spec.kind in ("choice", "text"):
        if not isinstance(value, str):
            bad("expected text")
        if spec.kind == "choice" and value not in spec.choices:
            bad(f"{value!r} is not one of {', '.join(spec.choices)}")
        return value
    if spec.kind == "time" and value == TRIGGERED and name == "sample_time":
        return value
    if spec.kind == "time" and isinstance(value, str) and "/" in value:
        # 1/3 stays exact: a sample time is a fraction, not a rounded number.
        from fractions import Fraction
        try:
            value = Fraction(value.replace(" ", ""))
        except (ValueError, ZeroDivisionError):
            pass
        else:
            if value <= 0 and spec.above == 0:
                bad("must be greater than 0")
            return str(value)
    result = workspace.field(value, spec.unit, path, name)
    if isinstance(result, complex) or (isinstance(result, np.ndarray) and np.iscomplexobj(result)):
        bad("must be real")
    if isinstance(result, str):
        bad("expected a number")
    if isinstance(result, np.ndarray) and not result.size:
        bad("is empty; at least one number is needed")
    if spec.kind == "any":
        return result.tolist() if isinstance(result, np.ndarray) else result
    if spec.kind in ("vector", "matrix"):
        array = np.atleast_2d(np.asarray(result, dtype=float))
        if spec.kind == "vector" and 1 not in array.shape and array.size:
            bad("expected a list of numbers")
        limits, plain = array.ravel().tolist(), array.ravel().tolist() if spec.kind == "vector" else array.tolist()
    else:
        if isinstance(result, np.ndarray):
            bad("expected one number")
        if spec.kind == "logical":
            if result not in (0, 1):
                bad("expected true or false")
            return bool(result)
        if spec.kind == "integer":
            if result != result or math.isinf(result) or result != round(result):
                bad("expected a whole number")
            result = int(result)
        limits, plain = [result], result
        if spec.kind == "time":
            from fractions import Fraction
            plain = str(Fraction(repr(float(result)))) if math.isfinite(result) else bad("must be finite")
    for v in limits:
        if v != v:
            bad("is not a number")
        if spec.low is not None and v < spec.low:
            bad(f"must be at least {spec.low:g}")
        if spec.high is not None and v > spec.high:
            bad(f"must be at most {spec.high:g}")
        if spec.above is not None and v <= spec.above:
            bad(f"must be greater than {spec.above:g}")
        if spec.below is not None and v >= spec.below:
            bad(f"must be less than {spec.below:g}")
    return plain
