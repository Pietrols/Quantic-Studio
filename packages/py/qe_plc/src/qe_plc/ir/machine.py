"""Runs an IR document. Each node becomes one Python closure once; no text is ever evaluated as code.

A place (variable, element, field) becomes a function that returns the container and the key of the value.
Containers are the dictionaries and lists of one instance, so two instances can never share a value.
"""
from __future__ import annotations

import math

from qe_core.automation.types import BITS, INTEGERS, RANGES, REALS

from ..blocks import BLOCK_TYPES
from ..errors import PlcError
from ..scan import InputPort
from . import types as T
from .model import SYMBOLS, load_ir

SHOWN = 64  # a larger array or structure is reported by its size in a step
COMPARISONS = {
    "eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b,
    "gt": lambda a, b: a > b, "le": lambda a, b: a <= b, "ge": lambda a, b: a >= b,
}
LOGICAL = {"and": lambda a, b: a and b, "or": lambda a, b: a or b, "xor": lambda a, b: a != b}
BITWISE = {"and": lambda a, b: a & b, "or": lambda a, b: a | b, "xor": lambda a, b: a ^ b}


def truncate(left, right):
    """Quotient without its fraction: toward zero."""
    quotient = abs(left) // abs(right)
    return quotient if (left >= 0) == (right > 0) else -quotient


INTEGER = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b, "div": truncate,
           "mod": lambda a, b: a - truncate(a, b) * b, "mul_time": lambda a, b: a * b, "div_time": truncate}
REAL = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
        "div": lambda a, b: a / b, "pow": lambda a, b: a**b}


class SubsetBlock:
    """An instance of the first library (quantic-0.1) in the memory form of the machine."""

    def __init__(self, kind):
        self.block = BLOCK_TYPES[kind]()
        self.values = self.block.state()

    def call(self, now, arguments):
        self.block.call(now, **arguments)
        self.values = self.block.state()


class Frame:
    """Memory of one instance of a program unit."""

    def __init__(self, values):
        self.values = values


def shown(value):
    """The value as a step reports it. Structures are copied, because the program may change them later."""
    if isinstance(value, (list, dict)):
        return T.copy(value) if len(value) <= SHOWN else {"elements": len(value)}
    return value


class Machine:
    """One program with its memory. `scan` has the interface and the trace of ScanEngine; each step also
    names the IR node that made it."""

    def __init__(self, document: dict, period_ms: int):
        if not isinstance(period_ms, int) or period_ms <= 0:
            raise ValueError("Scan period must be a positive whole number of milliseconds")
        self.document, self.types = load_ir(document), document["types"]
        self.period_ms, self.time_ms, self.scan_count = period_ms, 0, 0
        self.unit = document["units"][document["entry"]]
        self.rows = {row["key"]: row for row in self.unit["variables"]}
        self.body = self.block(self.unit["body"])
        self.frame = self.new_frame(self.unit)
        self.inputs = {k: InputPort(r["name"], r["type"]) for k, r in self.rows.items() if r["section"] == "input"}
        self.outputs = {k: r["name"] for k, r in self.rows.items() if r["section"] == "output"}
        self.temporary = [r for r in self.rows.values() if r["section"] == "temporary"]

    def new_frame(self, unit):
        return Frame({row["key"]: self.new(row) for row in unit["variables"]})

    def new(self, row):
        return SubsetBlock(row["type"]["block"]) if T.is_block(row["type"]) else T.copy(row["initial"])

    def accept(self, port, value):
        """An input value in the form of its type, or None when it is not one."""
        if port.type in tuple(REALS) and isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                value = float(value)
            except OverflowError:
                return None
            value = T.round32(value) if port.type == "REAL" else value
        return T.copy(value) if T.fits(value, port.type, self.types) else None

    # places: node -> function(frame) that returns (container, key)
    def place(self, node):
        return getattr(self, "at_" + node["op"])(node)

    def at_variable(self, node):
        key = node["variable"]
        return lambda f: (f.values, key)

    def at_field(self, node):
        base, key = self.place(node["base"]), node["field"]
        if T.is_block(node["base"]["type"]):
            def output(f):
                container, name = base(f)
                return container[name].values, key
            return output

        def field(f):
            container, name = base(f)
            return container[name], key
        return field

    def at_index(self, node):
        base = self.place(node["base"])
        parts = [(self.expression(item), low, high, item["span"][:2]) for item, (low, high) in zip(node["indices"], node["base"]["type"]["array"])]

        def element(f):
            container, name = base(f)
            offset = 0
            for index, low, high, where in parts:
                value = index(f)
                if not low <= value <= high:
                    raise PlcError("INDEX_RANGE", f"Index {value} is outside {low}..{high}", *where)
                offset = offset * (high - low + 1) + value - low
            return container[name], offset
        return element

    # expressions: node -> function(frame)
    def expression(self, node):
        return self.binary(node, node["op"]) if "left" in node else getattr(self, "ex_" + node["op"])(node)

    def ex_const(self, node):
        value = node["value"]
        return lambda f: value

    def ex_load(self, node):
        if node["place"]["op"] == "variable":
            return self.variable(node["place"]["variable"])
        place = self.place(node["place"])

        def load(f):
            container, key = place(f)
            return container[key]
        return load

    def variable(self, key):
        return lambda f: f.values[key]

    def ex_not(self, node):
        value = self.expression(node["value"])
        if node["type"] == "BOOL":
            return lambda f: not value(f)
        mask = RANGES[node["type"]][1]
        return lambda f: value(f) ^ mask

    def ex_neg(self, node):
        value = self.expression(node["value"])
        if node["type"] in REALS:
            return lambda f: -value(f)
        limit = self.limit(node)
        return lambda f: limit(-value(f))

    def ex_convert(self, node):
        value, source, target = self.expression(node["value"]), node["value"]["type"], node["type"]
        change, where = self.conversion(source, target), node["span"][:2]

        def convert(f):
            before = value(f)
            after = change(before)
            if after is None:
                code = "REAL_RANGE" if target in ("REAL", "LREAL") else "STRING_LENGTH" if T.is_string(target) else "CONVERSION_RANGE"
                raise PlcError(code, f"{str(before)[:60]} is outside {T.text(target)}", *where)
            return after
        return convert

    @staticmethod
    def conversion(source, target):
        """Function from a value of one type to the other; it returns None when the value does not fit."""
        if T.is_string(target):
            return lambda v: v if len(v) <= target["string"] else None
        if target in REALS:
            def real(v):
                v = float(v)
                v = T.round32(v) if target == "REAL" else v
                return v if math.isfinite(v) else None
            return real
        if target == "BOOL":
            return lambda v: v != 0
        low, high = RANGES[target]
        if source in REALS:  # nearest whole number, a tie goes to the even one
            def whole(v):
                v = round(v)
                return v if low <= v <= high else None
            return whole
        width = T.WIDTH.get(source)
        if width == T.WIDTH.get(target) and (source in BITS) != (target in BITS):
            size = 2**width  # the same bits, read in the other way
            return lambda v: (v - low) % size + low
        return lambda v: int(v) if low <= v <= high else None

    def limit(self, node):
        """Refuses a whole number or TIME result outside its type. Nothing wraps."""
        kind, where = node["type"], node["span"][:2]
        low, high = RANGES[kind]
        code = "TIME_OVERFLOW" if kind == "TIME" else "INT_OVERFLOW"

        def check(result):
            if low <= result <= high:
                return result
            raise PlcError(code, f"Result {result} is outside {kind} ({low} to {high})", *where)
        return check

    def binary(self, node, op):
        left, right, kind = self.expression(node["left"]), self.expression(node["right"]), node["left"]["type"]
        plain = COMPARISONS.get(op) or (LOGICAL if kind == "BOOL" else BITWISE).get(op)
        if plain:
            def compare(f):
                a, b = left(f), right(f)  # both sides always run, so a fault on the right is never hidden
                return plain(a, b)
            return compare
        where, divides, symbol = node["span"][:2], op in ("div", "mod", "div_time"), SYMBOLS[op]

        def operands(f):
            a, b = left(f), right(f)
            if divides and b == 0:
                raise PlcError("DIVIDE_BY_ZERO", "Division by zero", *where)
            return a, b
        if kind in INTEGERS or kind == "TIME":
            calculate, limit = INTEGER[op], self.limit(node)
            return lambda f: limit(calculate(*operands(f)))
        calculate, single = REAL[op], kind == "REAL"

        def real(f):
            a, b = operands(f)
            try:
                result = calculate(a, b)
                if not isinstance(result, complex):
                    result = T.round32(result) if single else result
                    if math.isfinite(result):
                        return result
            except (OverflowError, ZeroDivisionError):
                pass
            raise PlcError("REAL_RANGE", f"{symbol} has no finite {kind} result", *where)
        return real

    # statements: node -> function(frame, steps)
    def block(self, body):
        actions = [getattr(self, "do_" + node["op"])(node) for node in body]

        def run(f, steps):
            for action in actions:
                action(f, steps)
        return run

    def do_assign(self, node):
        value, place, copies = self.expression(node["value"]), self.place(node["target"]), isinstance(node["target"]["type"], dict)
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "assign", "target": self.shown_place(node["target"]),
                 "expression": node["text"]}

        def run(f, steps):
            result = value(f)
            container, key = place(f)
            container[key] = T.copy(result) if copies else result
            steps.append({**fixed, "value": shown(result)})
        return run

    def shown_place(self, node):
        if node["op"] == "variable":
            return self.rows[node["variable"]]["name"]
        inside = self.shown_place(node["base"])
        if node["op"] == "index":
            return inside + "[" + ", ".join(str(i["value"]) if i["op"] == "const" else ".." for i in node["indices"]) + "]"
        return f"{inside}.{node['field']}"

    def do_if(self, node):
        branches = [(self.expression(b["condition"]), self.block(b["body"]),
                     {"line": b["condition"]["span"][0], "node": b["condition"]["id"], "kind": "condition", "expression": b["text"]})
                    for b in node["branches"]]
        otherwise = None if node["otherwise"] is None else self.block(node["otherwise"])

        def run(f, steps):
            for condition, body, fixed in branches:
                result = condition(f)
                steps.append({**fixed, "value": result})
                if result:
                    body(f, steps)
                    return
            if otherwise is not None:
                otherwise(f, steps)
        return run

    def do_call_block(self, node):
        place, kind, where = self.place(node["instance"]), node["instance"]["type"]["block"], node["span"][:2]
        given = [(item["name"], self.expression(item["value"])) for item in node["inputs"]]
        name = self.shown_place(node["instance"])
        fixed = {"line": where[0], "node": node["id"], "kind": "call", "instance": name, "block": kind}

        def run(f, steps):
            arguments = {key: value(f) for key, value in given}
            if arguments.get("PT", 0) < 0:
                raise PlcError("TIMER_PRESET", f"{name} has a negative preset PT", *where)
            container, key = place(f)
            block = container[key]
            block.call(self.time_ms, arguments)
            steps.append({**fixed, "inputs": arguments, "outputs": dict(block.values)})
        return run

    def scan(self, input_values: dict) -> dict:
        """One scan at the current simulated time with the given input image."""
        values, image = self.frame.values, {}
        for key, port in self.inputs.items():
            if port.name in input_values:
                values[key] = self.accept(port, input_values[port.name])
                if values[key] is None:
                    raise ValueError(f"The value of input {port.name} does not fit {T.text(port.type)}")
            image[port.name] = T.copy(values[key])
        for row in self.temporary:
            values[row["key"]] = T.copy(row["initial"])
        steps = []
        self.body(self.frame, steps)
        trace = {"scan": self.scan_count, "time_ms": self.time_ms, "inputs": image, "steps": steps,
                 "outputs": {name: T.copy(values[key]) for key, name in self.outputs.items()},
                 "blocks": {self.rows[key]["name"]: dict(v.values) for key, v in values.items() if isinstance(v, SubsetBlock)}}
        self.scan_count += 1
        self.time_ms += self.period_ms
        return trace
