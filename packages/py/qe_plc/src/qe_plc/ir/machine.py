"""Runs an IR document. Each node becomes one Python closure once; no text is ever evaluated as code."""
from __future__ import annotations

import math
import struct

from qe_core.automation.types import RANGES

from ..blocks import BLOCK_TYPES
from ..errors import PlcError
from ..scan import InputPort
from .model import SYMBOLS, load_ir

COMPARISONS = {
    "eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b,
    "gt": lambda a, b: a > b, "le": lambda a, b: a <= b, "ge": lambda a, b: a >= b,
    "and": lambda a, b: a and b, "or": lambda a, b: a or b, "xor": lambda a, b: a != b,
}


def _round32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _truncate(left, right):
    quotient = abs(left) // abs(right)
    return quotient if (left >= 0) == (right > 0) else -quotient


INTEGER = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
           "div": _truncate, "mod": lambda a, b: a - _truncate(a, b) * b}
REAL = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
        "div": lambda a, b: a / b, "pow": lambda a, b: a**b}


class Machine:
    """One program with its memory. `scan` has the interface and the trace of ScanEngine; each step also
    names the IR node that made it."""

    def __init__(self, document: dict, period_ms: int):
        if not isinstance(period_ms, int) or period_ms <= 0:
            raise ValueError("Scan period must be a positive whole number of milliseconds")
        self.document = load_ir(document)
        self.period_ms, self.time_ms, self.scan_count = period_ms, 0, 0
        self.values, self.blocks = {}, {}
        self.rows = {row["key"]: row for row in document["unit"]["variables"]}
        for key, row in self.rows.items():
            if isinstance(row["type"], dict):
                self.blocks[key] = BLOCK_TYPES[row["type"]["block"]]()
            else:
                self.values[key] = _round32(row["initial"]) if row["type"] == "REAL" else row["initial"]
        self.inputs = {k: InputPort(r["name"], r["type"]) for k, r in self.rows.items() if r["section"] == "input"}
        self.outputs = {k: r["name"] for k, r in self.rows.items() if r["section"] == "output"}
        self.body = self.block(document["unit"]["body"])

    # expressions: node -> function without arguments
    def expression(self, node):
        op = node["op"]
        if "left" in node:
            return self.binary(node, op)
        return getattr(self, f"ex_{op}")(node)

    def ex_const(self, node):
        value = node["value"]
        return lambda: value

    def ex_load(self, node):
        values, key = self.values, node["variable"]
        return lambda: values[key]

    def ex_output(self, node):
        block, name = self.blocks[node["instance"]], node["output"]
        return lambda: getattr(block, name)

    def ex_not(self, node):
        value = self.expression(node["value"])
        return lambda: not value()

    def ex_neg(self, node):
        value = self.expression(node["value"])
        if node["type"] == "LREAL":
            return lambda: -value()
        limit = self.limit(node)
        return lambda: limit(-value())

    def ex_convert(self, node):
        value = self.expression(node["value"])
        if node["type"] == "LREAL":
            return lambda: float(value())
        line, column = node["span"][:2]

        def convert():
            try:
                result = _round32(value())
            except OverflowError:
                result = math.inf
            if not math.isfinite(result):
                raise PlcError("REAL_RANGE", "The value is outside REAL", line, column)
            return result
        return convert

    def limit(self, node):
        """Refuses an integer or TIME result outside its type. Nothing wraps."""
        kind, (line, column) = node["type"], node["span"][:2]
        low, high = RANGES[kind]
        code = "TIME_OVERFLOW" if kind == "TIME" else "INT_OVERFLOW"

        def check(result):
            if low <= result <= high:
                return result
            raise PlcError(code, f"Result {result} is outside {kind} ({low} to {high})", line, column)
        return check

    def binary(self, node, op):
        left, right = self.expression(node["left"]), self.expression(node["right"])
        if op in COMPARISONS:
            compare = COMPARISONS[op]

            def logical():
                a, b = left(), right()  # both sides always run, so a fault on the right is never hidden
                return compare(a, b)
            return logical
        line, column = node["span"][:2]
        divides, symbol = op in ("div", "mod"), SYMBOLS[op]

        def operands():
            a, b = left(), right()
            if divides and b == 0:
                raise PlcError("DIVIDE_BY_ZERO", "Division by zero", line, column)
            return a, b
        if node["type"] != "LREAL":
            calculate, limit = INTEGER[op], self.limit(node)
            return lambda: limit(calculate(*operands()))
        calculate = REAL[op]

        def real():
            a, b = operands()
            try:
                result = calculate(a, b)
                if not isinstance(result, complex) and math.isfinite(result):
                    return result
            except (OverflowError, ZeroDivisionError):
                pass
            raise PlcError("REAL_RANGE", f"{symbol} has no finite REAL result", line, column)
        return real

    # statements: node -> function(steps)
    def block(self, body):
        actions = [getattr(self, f"do_{node['op']}")(node) for node in body]

        def run(steps):
            for action in actions:
                action(steps)
        return run

    def do_assign(self, node):
        value, values, key = self.expression(node["value"]), self.values, node["target"]
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "assign", "target": self.rows[key]["name"],
                 "expression": node["text"]}

        def run(steps):
            values[key] = result = value()
            steps.append({**fixed, "value": result})
        return run

    def do_if(self, node):
        branches = [(self.expression(b["condition"]), self.block(b["body"]),
                     {"line": b["condition"]["span"][0], "node": b["condition"]["id"], "kind": "condition", "expression": b["text"]})
                    for b in node["branches"]]
        otherwise = None if node["otherwise"] is None else self.block(node["otherwise"])

        def run(steps):
            for condition, body, fixed in branches:
                result = condition()
                steps.append({**fixed, "value": result})
                if result:
                    body(steps)
                    return
            if otherwise is not None:
                otherwise(steps)
        return run

    def do_call_block(self, node):
        row, block = self.rows[node["instance"]], self.blocks[node["instance"]]
        kind, (line, column) = row["type"]["block"], node["span"][:2]
        given = [(item["name"], self.expression(item["value"])) for item in node["inputs"]]
        fixed = {"line": line, "node": node["id"], "kind": "call", "instance": row["name"], "block": kind}

        def run(steps):
            arguments = {name: value() for name, value in given}
            if arguments.get("PT", 0) < 0:
                raise PlcError("TIMER_PRESET", f"{row['name']} has a negative preset PT", line, column)
            block.call(self.time_ms, **arguments)
            steps.append({**fixed, "inputs": arguments, "outputs": block.state()})
        return run

    def scan(self, input_values: dict) -> dict:
        """One scan at the current simulated time with the given input image."""
        image = {}
        for key, port in self.inputs.items():
            self.values[key] = image[port.name] = input_values.get(port.name, self.values[key])
        steps = []
        self.body(steps)
        trace = {"scan": self.scan_count, "time_ms": self.time_ms, "inputs": image, "steps": steps,
                 "outputs": {name: self.values[key] for key, name in self.outputs.items()},
                 "blocks": {self.rows[key]["name"]: block.state() for key, block in self.blocks.items()}}
        self.scan_count += 1
        self.time_ms += self.period_ms
        return trace
