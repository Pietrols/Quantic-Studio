"""Runs an IR document. Each node becomes one Python closure once; no text is ever evaluated as code.

A place (variable, element, field) becomes a function that returns the container and the key of the value.
Containers are the dictionaries and lists of one instance, so two instances can never share a value.
"""
from __future__ import annotations

import math
from collections import deque

from qe_core.automation.types import BITS, INTEGERS, RANGES, REALS, SAFE_INTEGER

from .. import values as T
from ..blocks import BLOCK_TYPES
from ..errors import PlcError
from ..library.blocks import LibraryBlock
from ..library.functions import FunctionFault, evaluate
from ..scan import InputPort
from .model import LIBRARIES, SUBSET_LIBRARY, SYMBOLS, load_ir

SHOWN = 64  # a larger array or structure is reported by its size in a step
STEPS_IN_SCAN, STEPS_IN_RUN = 2000, 200_000  # steps of the working that are kept; the others are counted
TAIL = 100  # last steps of a scan, for the scan that a fault stops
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


class DamagedState(ValueError):
    """A stored state that does not belong to this program or is not complete. The message names the place."""


def _block_state(item):
    """Everything a timer, counter, edge or bistable remembers between two calls."""
    state = {"block": dict(vars(item.block))}
    return state | {"given": dict(item.given)} if isinstance(item, LibraryBlock) else state


def _load_block(item, state, place, latest=None):
    """Puts a stored state into a block. `latest` is the last time at which a timer can have been started, when that is known."""
    fresh = _block_state(item)
    if not isinstance(state, dict) or set(state) != set(fresh):
        raise DamagedState(f"{place} is not the state of a function block")
    for part, rows in fresh.items():
        if not isinstance(state[part], dict) or set(state[part]) != set(rows):
            raise DamagedState(f"{place} is not the state of this function block")
        for name, value in rows.items():
            found = state[part][name]
            low, high = RANGES["INT" if name in ("CV", "PV") else "TIME"]
            high = latest if name == "start" and latest is not None else high
            if type(found) is not type(value) or type(found) is int and not low <= found <= high:
                raise DamagedState(f"{place}.{name} has a wrong value")
    for name, value in state["block"].items():
        setattr(item.block, name, value)
    if isinstance(item, LibraryBlock):
        item.given = dict(state["given"])
    item.values = item.block.state()


class SubsetBlock:
    """An instance of the first library (quantic-0.1) in the memory form of the machine."""

    def __init__(self, kind):
        self.block = BLOCK_TYPES[kind]()
        self.values = self.block.state()

    def call(self, now, arguments):
        self.block.call(now, **arguments)
        self.values = self.block.state()

    def outputs(self):
        return dict(self.values)


class Frame:
    """Memory of one instance of a program unit, or of one function call.

    `values` holds its own variables. `references` tells for an in-out variable where the caller keeps the value.
    """

    def __init__(self, code, path):
        self.code, self.path, self.references = code, path, {}
        self.values = {row["key"]: code.new(row, path) for row in code.unit["variables"] if row["section"] != "in_out"}

    def outputs(self):
        return {self.code.rows[key]["name"]: shown(self.values[key]) for key in self.code.output_keys}


def _parts(value):
    """Number of single values in a value; the count stops soon after the limit of what is shown."""
    if not isinstance(value, (list, dict)):
        return 1
    if len(value) > SHOWN:
        return len(value)
    count = 0
    for part in value.values() if isinstance(value, dict) else value:
        count += _parts(part)
        if count > SHOWN:
            break
    return count


def shown(value):
    """The value as a step reports it. Structures are copied, because the program may change them later."""
    if isinstance(value, (list, dict)):
        return T.copy(value) if _parts(value) <= SHOWN else {"elements": len(value)}
    return value


class Machine:
    """One program with its memory. `scan` has the interface and the trace of ScanEngine; each step also
    names the IR node that made it, and the instance or function when it is not the program itself.

    `probe(machine, frame, node)` is called before each statement; the debugger leaves a scan there with an exception of its own.
    `stack` then holds the frames of the open calls, the program first. Without a probe neither costs anything in a statement."""

    def __init__(self, document: dict, period_ms: int, probe=None):
        if not isinstance(period_ms, int) or period_ms <= 0:
            raise ValueError("Scan period must be a positive whole number of milliseconds")
        self.document, self.types, self.units = load_ir(document), document["types"], document["units"]
        self.period_ms, self.time_ms, self.scan_count = period_ms, 0, 0
        self.probe, self.stack = probe, []
        self.step_limit, self.executed, self.steps, self.recorded, self.omitted = document["step_limit"], 0, [], 0, 0
        self.recording, self.tail = True, deque(maxlen=TAIL)  # a run may keep only the last steps of a scan
        self.codes = {}
        code = self.code(document["entry"])
        self.frame = Frame(code, "")
        self.inputs = {k: InputPort(r["name"], r["type"]) for k, r in code.rows.items() if r["section"] == "input"}
        self.output_names = {k: r["name"] for k, r in code.rows.items() if r["section"] == "output"}
        self.instances = {}
        self.find_instances(self.frame)

    def restart(self):
        """Every variable starts again with its start value, as when the controller is switched on. The count of scans goes on."""
        self.frame, self.instances = Frame(self.code(self.document["entry"]), ""), {}
        self.find_instances(self.frame)

    def code(self, key):
        """The compiled form of a program unit. Units never call themselves, so this ends."""
        if key not in self.codes:
            self.codes[key] = Code(self, self.units[key])
        return self.codes[key]

    def find_instances(self, frame):
        """Every function block instance by its path, for the report of a scan."""
        for key, value in frame.values.items():
            row = frame.code.rows[key]
            name = frame.path + row["name"]
            for path, item in [(name, value)] if not isinstance(value, list) else zip((f"{name}[{i}]" for i in T.labels(row["type"])), value):
                if isinstance(item, (Frame, SubsetBlock, LibraryBlock)) and len(self.instances) < SHOWN * 4:
                    self.instances[path] = item
                    if isinstance(item, Frame):
                        self.find_instances(item)

    def record(self, frame, step):
        """Keep a step of the working, up to the limits of a scan and of a run. The rest is counted."""
        step = {**step, "in": frame.path[:-1]} if frame.path else step
        self.tail.append(step)
        if not self.recording or self.step_limit is not None and (len(self.steps) >= STEPS_IN_SCAN or self.recorded >= STEPS_IN_RUN):
            self.omitted += 1
            return
        self.recorded += 1
        self.steps.append(step)

    def state(self) -> dict:
        """Everything this program remembers between two scans, as JSON values."""
        return {"scans": self.scan_count, "recorded": self.recorded, "values": self._saved(self.frame)}

    def _saved(self, frame):
        def save(value):
            if isinstance(value, Frame):
                return self._saved(value)
            if isinstance(value, (SubsetBlock, LibraryBlock)):
                return _block_state(value)
            return T.copy(value)
        return {key: [save(v) for v in value] if isinstance(value, list) else save(value) for key, value in frame.values.items()}

    def load(self, state, place="program"):
        """Take over a state that `state` gave. Each value is checked against its type. After DamagedState this machine is not usable."""
        if not isinstance(state, dict) or set(state) != {"scans", "recorded", "values"} or not all(
                type(state[k]) is int and 0 <= state[k] <= SAFE_INTEGER for k in ("scans", "recorded")):
            raise DamagedState(f"{place} is not the state of a program")
        self._load(self.frame, state["values"], place)
        self.scan_count, self.recorded, self.time_ms = state["scans"], state["recorded"], state["scans"] * self.period_ms

    def _load(self, frame, values, place):
        if not isinstance(values, dict) or set(values) != set(frame.values):
            raise DamagedState(f"{place} does not hold the variables of this program")
        for key, now in frame.values.items():
            row, found = frame.code.rows[key], values[key]
            here = f"{place}.{row['name']}"
            blocks = T.is_block(row["type"]["of"] if isinstance(row["type"], dict) and "array" in row["type"] else row["type"])
            if not blocks:
                if not T.held(found, row["type"], self.types):
                    raise DamagedState(f"{here} has a value outside {T.text(row['type'])}")
                if row["constant"] and found != now:
                    raise DamagedState(f"{here} is a constant with another value")
                frame.values[key] = T.copy(found)
                continue
            pairs = [(here, now, found)]
            if isinstance(now, list):
                if not isinstance(found, list) or len(found) != len(now):
                    raise DamagedState(f"{here} has another number of elements")
                pairs = [(f"{here}[{i}]", a, b) for i, a, b in zip(T.labels(row["type"]), now, found)]
            for where, item, part in pairs:
                if isinstance(item, Frame):
                    self._load(item, part, where)
                else:
                    _load_block(item, part, where)

    def accept(self, port, value):
        """An input value in the form of its type, or None when it is not one."""
        if port.type in tuple(REALS) and isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                value = float(value)
            except OverflowError:
                return None
            value = T.round32(value) if port.type == "REAL" else value
        return T.copy(value) if T.fits(value, port.type, self.types) else None

    def scan(self, input_values: dict, now: int | None = None) -> dict:
        """One scan with the given input image, at the time that follows from the period, or at `now` in whole milliseconds."""
        if now is not None:
            self.time_ms = now
        values, image = self.frame.values, {}
        for key, port in self.inputs.items():
            if port.name in input_values:
                values[key] = self.accept(port, input_values[port.name])
                if values[key] is None:
                    raise ValueError(f"The value of input {port.name} does not fit {T.text(port.type)}")
            image[port.name] = T.copy(values[key])
        self.steps, self.executed, self.omitted = [], 0, 0
        self.tail.clear()
        self.frame.code.run(self.frame)
        trace = {"scan": self.scan_count, "time_ms": self.time_ms, "inputs": image, "steps": self.steps,
                 "outputs": {name: T.copy(values[key]) for key, name in self.output_names.items()},
                 "blocks": {path: item.outputs() for path, item in self.instances.items()}}
        if self.omitted:
            trace["steps_omitted"] = self.omitted
        self.scan_count += 1
        self.time_ms += self.period_ms
        return trace


class Code:
    """One program unit as closures. A frame gives them the memory of the instance that runs."""

    def __init__(self, machine, unit):
        self.machine, self.unit = machine, unit
        self.rows = {row["key"]: row for row in unit["variables"]}
        self.references = {key for key, row in self.rows.items() if row["section"] == "in_out"}
        self.output_keys = [key for key, row in self.rows.items() if row["section"] == "output"]
        self.fresh = [row for row in self.rows.values() if row["section"] == "temporary"]
        self.body = self.block(unit["body"])

    def new(self, row, path):
        """The first value of a variable, or a new instance of its function block."""
        kind = row["type"]
        if isinstance(kind, dict) and "array" in kind and T.is_block(kind["of"]):
            return [self.instance(kind["of"], f"{path}{row['name']}[{i}].") for i in T.labels(kind)]
        return self.instance(kind, f"{path}{row['name']}.") if T.is_block(kind) else T.copy(row["initial"])

    def instance(self, kind, path):
        if "unit" in kind:
            return Frame(self.machine.code(kind["unit"]), path)
        return (SubsetBlock if kind["library"] == SUBSET_LIBRARY else LibraryBlock)(kind["block"])

    def run(self, frame):
        for row in self.fresh:
            frame.values[row["key"]] = T.copy(row["initial"])
        probed = self.machine.probe is not None
        if probed:
            self.machine.stack.append(frame)  # stays there when a fault or the debugger leaves the scan
        try:
            self.body(frame)
        except PlcError as error:
            if error.unit is None:
                error.unit = self.unit["name"].upper()  # the innermost unit: line and column are places in its text
            raise
        if probed:
            self.machine.stack.pop()

    # places: node -> function(frame) that returns (container, key)
    def place(self, node):
        return getattr(self, "at_" + node["op"])(node)

    def at_variable(self, node):
        key = node["variable"]
        if key in self.references:
            return lambda f: f.references[key]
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
        if node["place"]["op"] == "variable" and node["place"]["variable"] not in self.references:
            key = node["place"]["variable"]
            return lambda f: f.values[key]
        place = self.place(node["place"])

        def load(f):
            container, key = place(f)
            return container[key]
        return load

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

    # calls
    def arguments(self, node):
        """Function that evaluates the arguments in the caller: (input values, references)."""
        given = [(row["name"], self.expression(row["value"]), isinstance(row["value"]["type"], dict)) for row in node["inputs"]]
        places = [(row["name"], self.place(row["place"])) for row in node["in_outs"]]

        def evaluate(f):
            values = {key: T.copy(value(f)) if copies else value(f) for key, value, copies in given}
            return values, {key: place(f) for key, place in places}
        return evaluate

    def results(self, node, kinds):
        """Function that copies the outputs of a finished call to their targets."""
        moves = [(row["name"], self.place(row["target"]), self.widening(kinds[row["name"]], row["target"]["type"])) for row in node["outputs"]]

        def move(f, values):
            for key, place, widen in moves:
                T.store(*place(f), widen(values[key]))
        return move

    @staticmethod
    def widening(source, target):
        return float if target in tuple(REALS) and source not in tuple(REALS) else T.copy

    def ex_call(self, node):
        code = self.machine.code(node["unit"])
        evaluate = self.arguments(node)
        move = self.results(node, {k: code.rows[k]["type"] for k in code.output_keys})
        name, result, machine = code.unit["name"], node["unit"], self.machine
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "function", "function": name}

        def call(f):
            values, references = evaluate(f)
            frame = Frame(code, f"{f.path}{name}.")
            frame.values.update(values)
            frame.references = references
            code.run(frame)
            move(f, frame.values)
            machine.record(f, {**fixed, "inputs": {code.rows[k]["name"]: shown(v) for k, v in values.items()}, "value": shown(frame.values[result])})
            return frame.values[result]
        return call

    def ex_function(self, node):
        values, name, result = [self.expression(a) for a in node["arguments"]], node["name"], node["type"]
        kinds, where = [a["type"] for a in node["arguments"]], node["span"][:2]

        def call(f):
            try:
                return evaluate(name, [value(f) for value in values], kinds, result)
            except FunctionFault as fault:
                raise PlcError(fault.code, str(fault), *where) from None
        return call

    # statements: node -> function(frame) that returns None, or "exit", "continue" or "return" to leave the list
    def block(self, body):
        machine, limit = self.machine, self.machine.step_limit
        actions = [(getattr(self, "do_" + node["op"])(node), node["span"][:2]) for node in body]
        if machine.probe is not None:
            return self.watched(actions, body)

        def run(f):
            for action, where in actions:
                machine.executed += 1
                if limit is not None and machine.executed > limit:
                    raise PlcError("EXECUTION_LIMIT", f"The scan needs more than {limit} statements; a loop may not end", *where)
                left = action(f)
                if left is not None:
                    return left
            return None
        return run

    def watched(self, actions, body):
        """The same list of statements with the probe before each one."""
        machine, limit, probe = self.machine, self.machine.step_limit, self.machine.probe

        def run(f):
            for (action, where), node in zip(actions, body):
                machine.executed += 1
                if limit is not None and machine.executed > limit:
                    raise PlcError("EXECUTION_LIMIT", f"The scan needs more than {limit} statements; a loop may not end", *where)
                probe(machine, f, node)
                left = action(f)
                if left is not None:
                    return left
            return None
        return run

    def do_assign(self, node):
        value, place, whole = self.expression(node["value"]), self.place(node["target"]), isinstance(node["target"]["type"], dict)
        machine = self.machine
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "assign", "target": self.shown_place(node["target"]),
                 "expression": node["text"]}

        def run(f):
            result = value(f)
            container, key = place(f)
            if whole:
                result = T.copy(result)
                T.store(container, key, result)
            else:
                container[key] = result
            machine.record(f, {**fixed, "value": shown(result)})
        return run

    def shown_place(self, node):
        if node["op"] == "variable":
            return self.rows[node["variable"]]["name"]
        inside = self.shown_place(node["base"])
        if node["op"] == "index":
            return inside + "[" + ", ".join(str(i["value"]) if i["op"] == "const" else ".." for i in node["indices"]) + "]"
        return f"{inside}.{node['field']}"

    def condition(self, node, text):
        value, machine = self.expression(node), self.machine
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "condition", "expression": text}

        def test(f):
            result = value(f)
            machine.record(f, {**fixed, "value": result})
            return result
        return test

    def do_if(self, node):
        branches = [(self.condition(b["condition"], b["text"]), self.block(b["body"])) for b in node["branches"]]
        otherwise = None if node["otherwise"] is None else self.block(node["otherwise"])

        def run(f):
            for condition, body in branches:
                if condition(f):
                    return body(f)
            return None if otherwise is None else otherwise(f)
        return run

    def do_case(self, node):
        selector, machine = self.expression(node["selector"]), self.machine
        names, ranges = {}, []
        for body, branch in ((self.block(b["body"]), b) for b in node["branches"]):
            for label in branch["labels"]:
                if isinstance(label, str):
                    names[label] = body
                else:
                    ranges.append((*label, body))
        otherwise = None if node["otherwise"] is None else self.block(node["otherwise"])
        fixed = {"line": node["span"][0], "node": node["id"], "kind": "case", "expression": node["text"]}

        def run(f):
            value = selector(f)
            body = names.get(value) if names else next((b for low, high, b in ranges if low <= value <= high), None)
            machine.record(f, {**fixed, "value": value})
            body = body or otherwise
            return None if body is None else body(f)
        return run

    def turn(self, node):
        """Counts one turn of a loop, so that a loop without statements also meets the limit."""
        machine, limit, where = self.machine, self.machine.step_limit, node["span"][:2]

        def count():
            machine.executed += 1
            if limit is not None and machine.executed > limit:
                raise PlcError("EXECUTION_LIMIT", f"The scan needs more than {limit} statements; a loop may not end", *where)
        return count

    def do_for(self, node):
        start, end = self.expression(node["start"]), self.expression(node["end"])
        step = None if node["step"] is None else self.expression(node["step"])
        body, count, machine = self.block(node["body"]), self.turn(node), self.machine
        key, where = node["target"]["variable"], node["span"][:2]
        low, high = RANGES[node["target"]["type"]]
        fixed = {"line": where[0], "node": node["id"], "kind": "loop", "target": self.rows[key]["name"], "expression": node["text"]}

        def run(f):
            value, last, by = start(f), end(f), 1 if step is None else step(f)  # evaluated once, before the first turn
            if by == 0:
                raise PlcError("LOOP_STEP", "A step of 0 never ends", *where)
            f.values[key] = value
            while value <= last if by > 0 else value >= last:
                count()
                f.values[key] = value
                machine.record(f, {**fixed, "value": value})
                left = body(f)
                if left == "exit":
                    return None
                if left == "return":
                    return left
                value += by
                if low <= value <= high:
                    f.values[key] = value
            return None
        return run

    def do_while(self, node):
        condition, body, count, first = self.condition(node["condition"], node["text"]), self.block(node["body"]), self.turn(node), node["op"] == "while"

        def run(f):
            while not first or condition(f):
                count()
                left = body(f)
                if left == "exit":
                    return None
                if left == "return":
                    return left
                if not first and condition(f):
                    return None
            return None
        return run

    do_repeat = do_while

    def jump(self, node):
        signal = node["op"]
        return lambda f: signal

    do_exit = do_continue = do_return = jump

    def do_evaluate(self, node):
        value = self.expression(node["value"])

        def run(f):
            value(f)
        return run

    def do_call_block(self, node):
        kind, place, where = node["instance"]["type"], self.place(node["instance"]), node["span"][:2]
        evaluate_arguments, name, machine = self.arguments(node), self.shown_place(node["instance"]), self.machine
        fixed = {"line": where[0], "node": node["id"], "kind": "call", "instance": name, "block": T.text(kind)}
        if "unit" in kind:
            code = machine.code(kind["unit"])
            move = self.results(node, {k: code.rows[k]["type"] for k in code.output_keys})

            def run(f):
                container, key = place(f)
                instance = container[key]
                values, references = evaluate_arguments(f)
                instance.values.update(values)
                instance.references = references
                code.run(instance)
                move(f, instance.values)
                machine.record(f, {**fixed, "instance": instance.path[len(f.path):-1], "block": code.unit["name"],
                                   "inputs": {code.rows[k]["name"]: shown(v) for k, v in values.items()}, "outputs": instance.outputs()})
            return run

        move_outputs = self.results(node, LIBRARIES[kind["library"]][0][kind["block"]][1])

        def run_library(f):
            arguments = evaluate_arguments(f)[0]
            if arguments.get("PT", 0) < 0:
                raise PlcError("TIMER_PRESET", f"{name} has a negative preset PT", *where)
            container, key = place(f)
            block = container[key]
            block.call(machine.time_ms, arguments)
            move_outputs(f, block.values)
            machine.record(f, {**fixed, "inputs": arguments, "outputs": block.outputs()})
        return run_library
