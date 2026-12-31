"""The command window: runs statements and keeps variables (WP-6.20).

A session reaches numbers, linear systems and the models it was given. It has no files, no network and no Python. Every statement,
loop turn and call counts, and both a count and a time limit end a program that does not end by itself.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np
from scipy import linalg

from qe_circuit.errors import CircuitError

from .evaluate import (
    CONSTANTS,
    FUNCTIONS,
    MAX_ELEMENTS,
    LanguageError,
    _count,
    _plain,
    binary,
    dense,
    index,
    is_matrix,
    join,
    make_range,
    matrix,
    numeric,
    selection,
    simplify,
    truth,
)
from .program import parse_program

MAX_CALLS, MAX_OUTPUTS, MAX_TEXT = 60, 2000, 200_000
MAX_ORDER, MAX_BYTES = 300, 512_000_000
HEAVY = {"inv", "det", "rank", "cond", "expm", "eig", "norm", "poly", "ctrb", "obsv", "place", "observer", "lqr", "lqe", "ss"}
LONG = {"roots": 300, "poly": 300, "diag": 2000, "tf": MAX_ORDER, "zpk": MAX_ORDER, "conv": 20_000, "polyfit": 200_000}      # most elements of a vector


@dataclass
class Output:
    kind: str                 # text, plot
    text: str = ""
    plot: dict = field(default_factory=dict)


class Multi(tuple):
    """Several results of one function; the first one counts where only one is wanted."""


@dataclass
class Handle:
    names: tuple | None
    body: object              # an expression, or the name of a function
    captured: dict


class _Leave(Exception):
    pass


class _Break(_Leave):
    pass


class _Continue(_Leave):
    pass


class _Return(_Leave):
    pass


class Session:
    def __init__(self, models=None, max_steps=2_000_000, max_seconds=30.0):
        from . import commands
        self.models = dict(models or {})
        self.variables, self.functions = {}, {}
        self.max_steps, self.max_seconds = max_steps, max_seconds
        self.commands = commands.TABLE
        self._frames = [self.variables]
        self.outputs, self._written = [], 0

    # ---- running -----------------------------------------------------------------------------------------------------------

    def run(self, text):
        """Outputs of a program. A fault raises LanguageError with its place; results before it stay in `variables` and `outputs`."""
        self.outputs, self._written = [], 0
        self.steps, self.until = 0, time.monotonic() + self.max_seconds
        self._frames, self._calls, self._at = [self.variables], 0, (1, 1)
        tree = parse_program(text)
        for node in tree:                      # functions may be used before the line that defines them
            if node[0] == "function":
                self.functions[node[2]] = node
        from qe_circuit.design.linear import BUDGET
        token = BUDGET.set(lambda weight: self.count(self._at, weight))
        try:
            self.block(tree)
        except _Return:
            pass
        except (_Break, _Continue):
            raise LanguageError("break and continue belong inside a loop") from None
        except RecursionError:
            raise LanguageError("The program is nested too deeply") from None
        except MemoryError:
            raise LanguageError("The program needs more memory than it may use", self._at) from None
        except LanguageError:
            raise
        except CircuitError as exc:
            raise LanguageError(exc.message, self._at, exc.code) from None
        except (ArithmeticError, ValueError, TypeError, np.linalg.LinAlgError) as exc:      # a fault without a place of its own
            raise LanguageError(f"This statement has no result: {exc}", self._at) from None
        finally:
            BUDGET.reset(token)
        return self.outputs

    def count(self, position, weight=1):
        self.steps += weight
        if self.steps > self.max_steps:
            raise LanguageError(f"The program was stopped after {self.max_steps} steps", position, "STEP_LIMIT")
        if self.steps % 64 < weight and time.monotonic() > self.until:
            raise LanguageError(f"The program was stopped after {self.max_seconds:g} seconds", position, "TIME_LIMIT")

    def write(self, text):
        self._written += len(text)
        if len(self.outputs) >= MAX_OUTPUTS or self._written > MAX_TEXT:
            raise LanguageError("The program writes too much", code="OUTPUT_LIMIT")
        self.outputs.append(Output("text", text))

    def plot(self, title, curves, **options):
        if len(self.outputs) >= MAX_OUTPUTS:
            raise LanguageError("The program writes too much", code="OUTPUT_LIMIT")
        self.outputs.append(Output("plot", title, {"title": title, "curves": curves, **options}))

    def block(self, body):
        for node in body:
            self._at = node[1]
            self.count(node[1])
            getattr(self, "do_" + node[0])(node)

    def keep(self, name, value, position):
        """Stores a variable. What all variables hold together has a limit."""
        self.scope[name] = value
        if isinstance(value, (np.ndarray, Handle, dict)) or is_system(value):
            seen, total, open_ = set(), 0, [v for frame in self._frames for v in frame.values()]
            while open_:
                v = open_.pop()
                if isinstance(v, (float, bool, complex)) or id(v) in seen:
                    continue
                seen.add(id(v))
                if isinstance(v, np.ndarray):
                    total += v.nbytes
                elif isinstance(v, dict):
                    open_.extend(v.values())
                elif isinstance(v, Handle):
                    open_.extend(v.captured.values())
                elif is_system(v):
                    total += 8 * (v.order + v.outputs) * (v.order + v.inputs)
            if total > MAX_BYTES:
                del self.scope[name]
                raise LanguageError(f"The variables together would hold more than {MAX_BYTES // 1_000_000} MB", position, "MEMORY_LIMIT")

    @staticmethod
    def bounded(value, position):
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise LanguageError(f"A text has more than {MAX_TEXT} characters", position, "MEMORY_LIMIT")
        if is_system(value) and value.order > MAX_ORDER:
            raise LanguageError(f"A system has more than {MAX_ORDER} states", position, "SIZE_LIMIT")
        return value

    def do_function(self, node):
        pass

    def do_break(self, node):
        raise _Break

    def do_continue(self, node):
        raise _Continue

    def do_return(self, node):
        raise _Return

    def do_show(self, node):
        _, position, expression, quiet = node
        if expression[0] == "name" and expression[2] not in self.scope and (expression[2] in self.commands or expression[2] in self.functions):
            value = self.call_name(expression[2], [], position, 0)       # a command without arguments, such as who
        else:
            value = self.value(expression, 0)
        if value is None:
            return
        if isinstance(value, Multi):
            value = value[0]
        name = expression[2] if expression[0] == "name" and expression[2] in self.scope else "ans"
        self.keep(name, value, position)
        if not quiet:
            self.write(display(name, value))

    def do_assign(self, node):
        _, position, targets, expression, quiet = node
        value = self.value(expression, len(targets))
        if value is None:
            raise LanguageError("The right side gives no value", position)
        values = value if isinstance(value, Multi) else (value,)
        if len(targets) > len(values):
            raise LanguageError(f"{len(targets)} results are wanted, the right side gives {len(values)}", position)
        for target, v in zip(targets, values, strict=False):
            if target[0] == "skip":
                continue
            self.keep(target[1], v if target[0] == "name" else self.replaced(target, v, position), position)
            if not quiet:
                self.write(display(target[1], self.scope[target[1]]))

    def replaced(self, target, value, position):
        """x(...) = value on a copy: another name for the same matrix keeps its values. The matrix grows with zeros where needed."""
        old = self.scope.get(target[1], np.zeros((0, 0)))
        array = matrix(numeric(old, position))
        new = matrix(numeric(value, position))
        arguments = target[2]
        if len(arguments) not in (1, 2):
            raise LanguageError("One or two indices are needed", position, "INDEX")
        if len(arguments) == 1:
            column = array.shape[1] == 1 and array.shape[0] > 1
            if array.size and 1 not in array.shape:
                flat = array.ravel(order="F").astype(complex if np.iscomplexobj(new) else array.dtype)
                pick = selection(arguments[0], flat.size, self.value, position)
                if pick.size and pick.max() >= flat.size:
                    raise LanguageError("A matrix does not grow with one index", position, "INDEX")
                flat[pick] = _fill(new, pick.size, position)
                return simplify(flat.reshape(array.shape, order="F"))
            picks = [selection(arguments[0], array.size, self.value, position)]
            picks = [picks[0], np.array([0])] if column else [np.array([0]), picks[0]]
            new = _fill(new, picks[0].size * picks[1].size, position).reshape(picks[0].size, picks[1].size)
        else:
            sizes = [n if n or a[0] != "colon" else s for n, a, s in zip(array.shape, arguments, new.shape, strict=True)]
            picks = [selection(a, n, self.value, position) for a, n in zip(arguments, sizes, strict=True)]
            wanted = (picks[0].size, picks[1].size)
            if new.size != 1 and new.shape != wanted:
                raise LanguageError(f"A {new.shape[0]} by {new.shape[1]} value does not fit {wanted[0]} by {wanted[1]} places", position)
        shape = tuple(max([n, *(p + 1)]) if p.size else n for n, p in zip(array.shape, picks, strict=True))
        if shape[0] * shape[1] > MAX_ELEMENTS:
            raise LanguageError(f"A matrix has more than {MAX_ELEMENTS} elements", position)
        out = np.zeros(shape, dtype=complex if np.iscomplexobj(array) or np.iscomplexobj(new) else float)
        out[: array.shape[0], : array.shape[1]] = array
        out[np.ix_(*picks)] = new
        return simplify(out)

    def do_if(self, node):
        for test, body in node[2]:
            if test is None or truth(self.value(test), node[1]):
                return self.block(body)

    def do_while(self, node):
        while truth(self.value(node[2]), node[1]):
            self.count(node[1])
            try:
                self.block(node[3])
            except _Break:
                break
            except _Continue:
                continue

    def do_for(self, node):
        over = matrix(numeric(self.value(node[3]), node[1]))
        for k in range(over.shape[1] if over.size else 0):
            self.count(node[1])
            self.scope[node[2]] = simplify(over[:, [k]])
            try:
                self.block(node[4])
            except _Break:
                break
            except _Continue:
                continue

    # ---- values ----------------------------------------------------------------------------------------------------------------

    @property
    def scope(self):
        return self._frames[-1]

    def value(self, node, wanted=1):
        kind, position = node[0], node[1]
        self.count(position)
        if kind in ("number", "string"):
            return simplify(node[2])
        if kind == "group":
            return self.value(node[2])
        if kind == "name":
            name = node[2]
            if name in self.scope:
                return self.scope[name]
            if name in CONSTANTS:
                return CONSTANTS[name]
            return self.call_name(name, [], position, wanted)
        if kind == "unary":
            value = self.one(node[3])
            if is_system(value):
                return -value if node[2] == "-" else value if node[2] == "+" else numeric(value, position)
            value = numeric(value, position)
            return simplify(np.logical_not(value) if node[2] == "~" else -_plain(value) if node[2] == "-" else _plain(value))
        if kind == "binary":
            op = node[2]
            if op in ("&&", "||"):
                if truth(self.one(node[3]), position) == (op == "||"):
                    return op == "||"
                return truth(self.one(node[4]), position)
            left, right = self.one(node[3]), self.one(node[4])
            if is_system(left) or is_system(right):
                return self.bounded(self.system_operator(op, left, right, position), position)
            if isinstance(left, str) and isinstance(right, str) and op in ("==", "~="):
                return (left == right) == (op == "==")
            return binary(op, left, right, position)
        if kind == "transpose":
            value = numeric(self.one(node[3]), position)
            return simplify(np.conj(matrix(value)).T if node[2] == "'" else matrix(value).T)
        if kind == "range":
            return make_range(*(1.0 if part is None else self.one(part) for part in node[2:5]), position)
        if kind == "matrix":
            cells = [[self.one(cell) for cell in row] for row in node[2]]
            if any(isinstance(c, str) for row in cells for c in row):
                if len(cells) == 1 and all(isinstance(c, str) for c in cells[0]):
                    return self.bounded("".join(cells[0]), position)
                raise LanguageError("Texts and numbers do not mix in a matrix", position)
            return join(cells, position)
        if kind == "handle":
            if node[2] is None:
                return Handle(None, node[3], {})
            return Handle(node[2], node[3], dict(self.scope))
        if kind == "field":
            value = self.one(node[2])
            if not isinstance(value, dict) or node[3] not in value:
                known = f"; it has: {', '.join(value)}" if isinstance(value, dict) else ""
                raise LanguageError(f"There is no field {node[3]!r}{known}", position)
            return value[node[3]]
        if kind == "call":
            return self.call(node, wanted)
        if kind == "end":
            raise LanguageError("end stands only inside an index", position)
        raise LanguageError("This is not a value", position)

    def one(self, node):
        value = self.value(node)
        if isinstance(value, Multi):
            value = value[0]
        if value is None:
            raise LanguageError("This gives no value", node[1])
        return value

    def call(self, node, wanted):
        target, position = node[2], node[1]
        if target[0] == "name" and target[2] not in self.scope:
            return self.call_name(target[2], node[3], target[1], wanted)
        held = self.one(target)
        if isinstance(held, Handle):
            return self.call_handle(held, [self.one(a) for a in node[3]], position, wanted)
        if is_system(held):
            raise LanguageError("A system has no elements; use evalfr(g, s) for its value at s", position)
        return index(held, node[3], self.one, position)

    def call_name(self, name, arguments, position, wanted):
        if name in self.functions:
            return self.call_own(self.functions[name], [self.one(a) for a in arguments], position, wanted)
        if name not in self.commands and name not in FUNCTIONS:
            import difflib
            near = difflib.get_close_matches(name, {*self.commands, *FUNCTIONS, *self.functions, *self.scope}, 3)
            raise LanguageError(f"{name!r} is not a variable, and no command of this window has that name" + (f". Similar: {', '.join(near)}" if near else ". `help` lists the commands"),
                                position, "UNKNOWN_NAME")
        values = [":" if a[0] == "colon" else self.one(a) for a in arguments]
        return self.apply(name, values, position, wanted)

    def apply(self, name, values, position, wanted=1):
        for v in values:
            if is_matrix(v) and name in HEAVY:
                dense(v, position)
            if is_matrix(v) and 1 in v.shape and v.size > LONG.get(name, v.size):
                raise LanguageError(f"{name} takes at most {LONG[name]} elements", position, "SIZE_LIMIT")
        try:
            if name in self.commands:
                result = self.commands[name].run(self, wanted, *values)
            else:
                result = FUNCTIONS[name](*(numeric(v, position) for v in values))
        except LanguageError as exc:
            if exc.position != (1, 1) or exc.code.endswith("LIMIT"):
                raise
            raise LanguageError(f"{name}: {exc.message.rsplit(' (line', 1)[0]}", position, exc.code) from None
        except CircuitError as exc:
            raise LanguageError(f"{name}: {exc.message}", position, exc.code) from None
        except TypeError as exc:
            if "argument" in str(exc):
                usage = f". Use: {self.commands[name].usage}" if name in self.commands else ""
                raise LanguageError(f"{name}: wrong number of arguments{usage}", position) from None
            raise LanguageError(f"{name}: wrong kind of argument", position) from None
        except (ValueError, np.linalg.LinAlgError, OverflowError, ZeroDivisionError) as exc:
            raise LanguageError(f"{name}: {exc}", position) from None
        self.count(position)
        self.bounded(result, position)
        return result if result is None or isinstance(result, (Multi, dict, str, Handle)) or is_system(result) else simplify(result)

    def call_own(self, function, values, position, wanted):
        _, _, name, inputs, outputs, body = function
        if len(values) > len(inputs):
            raise LanguageError(f"{name} takes {len(inputs)} arguments, {len(values)} were given", position)
        self._calls += 1
        if self._calls > MAX_CALLS:
            raise LanguageError(f"{name} calls itself too often", position, "CALL_LIMIT")
        self._frames.append(dict(zip(inputs, values, strict=False)))
        try:
            self.block(body)
        except _Return:
            pass
        finally:
            frame = self._frames.pop()
            self._calls -= 1
        found = []
        for out in outputs[: max(wanted, 1)]:
            if out not in frame:
                if found or not wanted:
                    break
                raise LanguageError(f"{name} ends without a value for {out!r}", position)
            found.append(frame[out])
        return None if not found else found[0] if len(found) == 1 else Multi(found)

    def call_handle(self, handle, values, position, wanted=1):
        if handle.names is None:
            return self.call_own(self.functions[handle.body], values, position, wanted) if handle.body in self.functions else self.apply(handle.body, values, position, wanted)
        if len(values) != len(handle.names):
            raise LanguageError(f"The function takes {len(handle.names)} arguments, {len(values)} were given", position)
        self._calls += 1
        if self._calls > MAX_CALLS:
            raise LanguageError("The function calls itself too often", position, "CALL_LIMIT")
        self._frames.append({**handle.captured, **dict(zip(handle.names, values, strict=True))})
        try:
            return self.value(handle.body, wanted)
        finally:
            self._frames.pop()
            self._calls -= 1

    def system_operator(self, op, left, right, position):
        for v in (left, right):
            if not is_system(v):
                numeric(v, position)
        try:
            if op == "+":
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if op == "/":
                return left / right
            if op == "^" and is_system(left) and isinstance(right, float):
                if abs(right) * max(left.order, 1) > MAX_ORDER:
                    raise LanguageError(f"A system would have more than {MAX_ORDER} states", position, "SIZE_LIMIT")
                return left ** right
        except CircuitError as exc:
            raise LanguageError(exc.message, position, exc.code) from None
        raise LanguageError(f"Operator {op!r} is not defined for systems", position)


def is_system(value):
    from qe_circuit.design.linear import LTI
    return isinstance(value, LTI)


def _fill(new, size, position):
    if new.size == 1:
        return np.full(size, new.ravel()[0])
    if new.size != size:
        raise LanguageError(f"{new.size} values do not fit {size} places", position)
    return new.ravel(order="F")


def number(v, digits=5):
    if isinstance(v, (bool, np.bool_)):
        return "1" if v else "0"
    if isinstance(v, complex) or np.iscomplexobj(v):
        v = complex(v)
        return f"{v.real:.{digits}g} {'-' if v.imag < 0 or (v.imag == 0 and math.copysign(1, v.imag) < 0) else '+'} {abs(v.imag):.{digits}g}i"
    return f"{float(v):.{digits}g}"


def display(name, value):
    if isinstance(value, str):
        return f"{name} = {value}"
    if isinstance(value, dict):
        return f"{name} =\n" + "\n".join("  " + display(k, v).replace("\n", "\n  ") for k, v in value.items())
    if isinstance(value, Handle):
        return f"{name} = function" + (f" of {', '.join(value.names)}" if value.names else f" {value.body}")
    if is_system(value):
        return f"{name} = {value!r}"
    if is_matrix(value):
        if not value.size:
            return f"{name} = [] ({value.shape[0]} by {value.shape[1]})"
        shown = value[:50, :20]
        cells = [[number(v) for v in row] for row in shown]
        width = max(len(c) for row in cells for c in row)
        tail = f"\n  ... ({value.shape[0]} by {value.shape[1]})" if shown.shape != value.shape else ""
        return f"{name} =\n" + "\n".join("  " + "  ".join(c.rjust(width) for c in row) for row in cells) + tail
    return f"{name} = {number(value)}"


__all__ = ["Handle", "Multi", "Output", "Session", "_count", "display", "linalg"]
