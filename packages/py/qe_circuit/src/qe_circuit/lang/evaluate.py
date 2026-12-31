"""Values and operators. A value is a float, complex, bool, text or a two-dimensional array.

No Python code runs: a name is a variable of the scope or a function of the table below, and nothing else.
"""
from __future__ import annotations

import math
import warnings

import numpy as np

from .parser import LanguageError

MAX_ELEMENTS, MAX_DENSE = 4_000_000, 1000
CONSTANTS = {"pi": math.pi, "e": math.e, "true": True, "false": False, "inf": math.inf, "Inf": math.inf, "eps": 2.0**-52,
             "i": 1j, "j": 1j, "nan": math.nan, "NaN": math.nan}


def simplify(value):
    """One element becomes a scalar, a complex value without imaginary part becomes real."""
    if isinstance(value, np.ndarray):
        if value.ndim < 2:
            value = value.reshape(1, -1) if value.ndim else value.reshape(1, 1)
        if value.size > MAX_ELEMENTS:
            raise LanguageError(f"A matrix has more than {MAX_ELEMENTS} elements")
        if value.size == 1:
            return simplify(value.item())
        if np.iscomplexobj(value) and not value.imag.any():
            value = value.real
        return value.astype(float) if value.dtype.kind in "iu" else value
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, complex) and value.imag == 0:
        return value.real
    return float(value) if isinstance(value, int) and not isinstance(value, bool) else value


def matrix(value):
    return value if isinstance(value, np.ndarray) else np.array([[value]])


def is_matrix(value):
    return isinstance(value, np.ndarray)


def numeric(value, position=(1, 1)):
    if isinstance(value, (bool, float, complex)) or is_matrix(value):
        return value
    raise LanguageError(f"Expected a number, found {type(value).__name__}", position)


def _size(value):
    r, c = matrix(value).shape
    return f"{r} by {c}"


def _elementwise(name, function):
    def run(a, b, position):
        if is_matrix(a) and is_matrix(b) and a.shape != b.shape:
            fits = all(x == y or 1 in (x, y) for x, y in zip(a.shape, b.shape, strict=True))
            if not fits:
                raise LanguageError(f"Sizes {_size(a)} and {_size(b)} do not fit operator {name!r}", position)
            _fits(max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1]), position)
        return function(a, b)
    return run


def _power(a, b):
    if is_matrix(a) or is_matrix(b):
        base = np.asarray(a)
        whole = np.all(np.asarray(b) == np.round(np.real(b)))
        return np.power(base.astype(complex) if not whole and np.any(np.real(base) < 0) else base.astype(complex if np.iscomplexobj(base) else float), b)
    if a == 0 and np.real(b) < 0:
        return math.inf
    return a ** b   # Python gives a complex value for a negative base with a fraction


def _divide(a, b):
    if is_matrix(a) or is_matrix(b):
        return np.true_divide(a, b)
    if b == 0:
        return math.nan if a == 0 or a != a else (math.inf if np.real(a) > 0 else -math.inf)
    return a / b


def _real(function):
    def run(a, b):
        return function(np.real(a), np.real(b))
    return run


ELEMENTWISE = {name: _elementwise(name, f) for name, f in {
    "+": lambda a, b: a + b if is_matrix(a) or is_matrix(b) else _plain(a) + _plain(b), "-": lambda a, b: np.subtract(_plain(a), _plain(b)),
    ".*": lambda a, b: np.multiply(_plain(a), _plain(b)), "./": _divide, ".\\": lambda a, b: _divide(b, a), ".^": _power,
    "==": lambda a, b: np.equal(a, b), "~=": lambda a, b: np.not_equal(a, b), "<": _real(np.less), "<=": _real(np.less_equal),
    ">": _real(np.greater), ">=": _real(np.greater_equal), "&": lambda a, b: np.logical_and(a, b), "|": lambda a, b: np.logical_or(a, b)}.items()}


def _plain(value):
    if is_matrix(value):
        return value.astype(float) if value.dtype == bool else value
    return float(value) if isinstance(value, bool) else value


def solve(a, b, position=(1, 1)):
    """x of a * x = b; least squares when a is not square."""
    a, b = matrix(a), matrix(b)
    if a.shape[0] != b.shape[0]:
        raise LanguageError(f"Sizes {_size(a)} and {_size(b)} do not fit a division", position)
    dense(a, position)
    if a.shape[0] != a.shape[1]:
        return np.linalg.lstsq(a, b, rcond=None)[0]
    scale = np.abs(a).max(axis=1, keepdims=True)
    if not a.size or not scale.all() or np.linalg.cond(a / scale) > 1 / np.finfo(float).eps:
        raise LanguageError("The matrix is singular", position, "SINGULAR")
    return np.linalg.solve(a, b)


def dense(a, position=(1, 1)):
    """Work that grows with the cube of the size cannot be stopped half way, so the size has a limit."""
    if min(a.shape, default=0) > MAX_DENSE:
        raise LanguageError(f"This operation takes matrices up to {MAX_DENSE} by {MAX_DENSE}", position, "SIZE_LIMIT")
    return a


def _fits(rows, columns, position):
    if rows * columns > MAX_ELEMENTS:
        raise LanguageError(f"The result would have more than {MAX_ELEMENTS} elements", position)


def binary(op, a, b, position=(1, 1)):
    a, b = numeric(a, position), numeric(b, position)
    both = is_matrix(a) and is_matrix(b)
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        if op == "*" and both:
            if a.shape[1] != b.shape[0]:
                raise LanguageError(f"Sizes {_size(a)} and {_size(b)} do not fit a matrix product", position)
            _fits(a.shape[0], b.shape[1], position)
            return simplify(_plain(a) @ _plain(b))
        if op == "/" and is_matrix(b):
            return simplify(solve(_plain(b).T, _plain(matrix(a)).T, position).T)
        if op == "\\" and is_matrix(a):
            return simplify(solve(_plain(a), _plain(matrix(b)), position))
        if op == "^" and (is_matrix(a) or is_matrix(b)):
            if is_matrix(b) or not np.isfinite(b) or b != int(np.real(b)) or a.shape[0] != a.shape[1]:
                raise LanguageError("A matrix power needs a square matrix and a whole exponent", position)
            base = a if b >= 0 else solve(a, np.eye(len(a)), position)
            dense(a, position)
            return simplify(np.linalg.matrix_power(_plain(base), abs(int(b))))
        name = {"*": ".*", "/": "./", "\\": ".\\", "^": ".^"}.get(op, op)
        try:
            return simplify(ELEMENTWISE[name](a, b, position))
        except OverflowError as exc:
            raise LanguageError("The result is too large", position) from exc


def truth(value, position=(1, 1)):
    value = numeric(value, position)
    return bool(np.all(value)) and matrix(value).size > 0


def _map(function, real_from=None, complex_function=None):
    """An elementwise function; outside its real range the complex form is used when there is one."""
    def run(x):
        x = _plain(numeric(x))
        with np.errstate(all="ignore"):
            if complex_function and not np.iscomplexobj(x) and real_from is not None and np.any(np.asarray(x) < real_from):
                x = np.asarray(x, dtype=complex)
            return simplify(np.asarray((complex_function or function) (x) if np.iscomplexobj(x) and complex_function else function(x)))
    return run


def _fold(function, empty=None):
    """max(a, b) elementwise, or max(v) over a vector and over the columns of a matrix."""
    def run(x, y=None):
        if y is not None:
            return simplify(np.asarray(function[0](_plain(numeric(x)), _plain(numeric(y)))))
        x = matrix(_plain(numeric(x)))
        return simplify(function[1](x, axis=1 if x.shape[0] == 1 else 0))
    return run


def _reduce(function):
    def run(x):
        x = matrix(_plain(numeric(x)))
        return simplify(function(x, axis=1 if x.shape[0] == 1 else 0))
    return run


def _make(fill):
    def run(rows=1.0, columns=None):
        r, c = _count(rows), _count(rows if columns is None else columns)
        if r * c > MAX_ELEMENTS:
            raise LanguageError(f"A matrix has more than {MAX_ELEMENTS} elements")
        return simplify(fill(r, c))
    return run


def _count(value):
    value = numeric(value)
    if is_matrix(value) or value != value or value != int(np.real(value)) or value < 0:
        raise LanguageError("Expected a whole number of elements")
    return int(value)


FUNCTIONS = {
    "sin": _map(np.sin), "cos": _map(np.cos), "tan": _map(np.tan), "asin": _map(np.arcsin), "acos": _map(np.arccos), "atan": _map(np.arctan),
    "sinh": _map(np.sinh), "cosh": _map(np.cosh), "tanh": _map(np.tanh), "exp": _map(np.exp), "abs": _map(np.abs), "sign": _map(np.sign),
    "log": _map(np.log, 0, np.log), "log10": _map(np.log10, 0, np.log10), "log2": _map(np.log2, 0, np.log2), "sqrt": _map(np.sqrt, 0, np.sqrt),
    "floor": _map(np.floor), "ceil": _map(np.ceil), "fix": _map(np.trunc),
    "round": _map(lambda x: np.sign(x) * np.floor(np.abs(x) + 0.5)),   # half away from zero, unlike NumPy
    "real": _map(np.real), "imag": _map(np.imag), "conj": _map(np.conj), "angle": _map(np.angle),
    "atan2": lambda y, x: simplify(np.asarray(np.arctan2(numeric(y), numeric(x)))),
    "hypot": lambda y, x: simplify(np.asarray(np.hypot(numeric(y), numeric(x)))),
    "mod": lambda a, b: simplify(np.asarray(np.where(np.asarray(b) == 0, a, np.mod(a, np.where(np.asarray(b) == 0, 1, b))))),
    "rem": lambda a, b: simplify(np.asarray(np.where(np.asarray(b) == 0, np.nan, np.fmod(a, np.where(np.asarray(b) == 0, 1, b))))),
    "min": _fold((np.minimum, np.min)), "max": _fold((np.maximum, np.max)), "sum": _reduce(np.sum), "prod": _reduce(np.prod), "mean": _reduce(np.mean),
    "zeros": _make(lambda r, c: np.zeros((r, c))), "ones": _make(lambda r, c: np.ones((r, c))), "eye": _make(np.eye),
    "numel": lambda x: float(matrix(x).size), "length": lambda x: float(max(matrix(x).shape) if matrix(x).size else 0),
}


def evaluate(tree, lookup, functions=FUNCTIONS):
    """Value of a tree. `lookup(name)` returns a variable or raises KeyError."""
    kind, position = tree[0], tree[1]
    if kind in ("number", "string"):
        return simplify(tree[2])
    if kind == "group":
        return evaluate(tree[2], lookup, functions)
    if kind == "name":
        try:
            return lookup(tree[2])
        except KeyError:
            if tree[2] in CONSTANTS:
                return CONSTANTS[tree[2]]
            hint = " It is a function and needs arguments." if tree[2] in functions else ""
            raise LanguageError(f"Unknown name {tree[2]!r}.{hint}", position, "UNKNOWN_NAME") from None
    if kind == "unary":
        value = numeric(evaluate(tree[3], lookup, functions), position)
        if tree[2] == "~":
            return simplify(np.logical_not(value))
        return simplify(-_plain(value) if tree[2] == "-" else _plain(value))
    if kind == "binary":
        op = tree[2]
        left = evaluate(tree[3], lookup, functions)
        if op in ("&&", "||"):
            if truth(left, position) == (op == "||"):
                return op == "||"
            return truth(evaluate(tree[4], lookup, functions), position)
        return binary(op, left, evaluate(tree[4], lookup, functions), position)
    if kind == "transpose":
        value = numeric(evaluate(tree[3], lookup, functions), position)
        return simplify(np.conj(matrix(value)).T if tree[2] == "'" else matrix(value).T)
    if kind == "range":
        return make_range(*(1.0 if part is None else evaluate(part, lookup, functions) for part in tree[2:5]), position)
    if kind == "matrix":
        return join([[evaluate(cell, lookup, functions) for cell in row] for row in tree[2]], position)
    if kind == "call" and tree[2][0] == "name":
        name = tree[2][2]
        try:
            held = lookup(name)
        except KeyError:
            if name not in functions:
                raise LanguageError(f"Unknown function {name!r}", position, "UNKNOWN_NAME") from None
            return call(functions[name], name, [evaluate(a, lookup, functions) for a in tree[3]], position)
        return index(held, tree[3], lambda a: evaluate(a, lookup, functions), position)
    raise LanguageError("This is not allowed in an expression", position)


def call(function, name, arguments, position):
    try:
        return function(*arguments)
    except LanguageError as exc:
        raise LanguageError(f"{name}: {exc.message.rsplit(' (line', 1)[0]}", position, exc.code) from None
    except TypeError as exc:
        if "argument" in str(exc):
            raise LanguageError(f"Wrong number of arguments for {name!r}", position) from None
        raise LanguageError(f"{name}: wrong kind of argument", position) from None
    except (ValueError, np.linalg.LinAlgError) as exc:
        raise LanguageError(f"{name}: {exc}", position) from None


def make_range(first, step, last, position):
    first, step, last = (np.real(numeric(v, position)) for v in (first, step, last))
    if any(np.ndim(v) for v in (first, step, last)) or step == 0 or not all(map(math.isfinite, (first, step, last))):
        raise LanguageError("A range needs finite numbers and a step that is not zero", position)
    count = math.floor((last - first) / step * (1 + 1e-15) + 1e-10) + 1
    if count > MAX_ELEMENTS:
        raise LanguageError(f"A range has more than {MAX_ELEMENTS} elements", position)
    return simplify(first + step * np.arange(max(count, 0), dtype=float).reshape(1, -1))


def join(rows, position):
    if not rows:
        return np.zeros((0, 0))
    _fits(sum(matrix(numeric(c, position)).size for row in rows for c in row), 1, position)
    try:
        parts = [np.hstack([m for m in (matrix(numeric(c, position)) for c in row) if m.size or len(row) == 1]) for row in rows]
        return simplify(np.vstack([p for p in parts if p.size or len(parts) == 1]))
    except ValueError as exc:
        raise LanguageError("The rows or blocks of the matrix have different sizes", position) from exc


def selection(node, size, compute, position):
    """Zero-based indices of one subscript; `end` is the size of that dimension."""
    if node[0] == "colon":
        return np.arange(size)
    value = compute(_with_end(node, size))
    array = matrix(numeric(value, position))
    if array.dtype == bool:
        if array.size > size and array.ravel()[size:].any():
            raise LanguageError(f"Index beyond the {size} elements", position, "INDEX")
        return np.flatnonzero(array.ravel(order="F"))
    whole = np.round(np.real(array))
    if np.any(whole != array) or np.any(whole < 1) or np.any(whole > 1e15):
        raise LanguageError("An index must be a whole number from 1", position, "INDEX")
    return whole.ravel(order="F").astype(int) - 1


def _with_end(node, size):
    if node[0] == "end":
        return ("number", node[1], float(size))
    if node[0] == "call":   # `end` inside another index belongs to that one
        return node
    return tuple(_with_end(p, size) if isinstance(p, tuple) and p and isinstance(p[0], str) and len(p) > 1 and isinstance(p[1], tuple)
                 else p for p in node)


def index(value, arguments, compute, position):
    array = matrix(numeric(value, position))
    if not arguments:
        return value
    if len(arguments) > 2:
        raise LanguageError("Only one or two indices are supported", position, "INDEX")
    sizes = [array.size] if len(arguments) == 1 else array.shape
    picks = [selection(a, n, compute, position) for a, n in zip(arguments, sizes, strict=True)]
    for pick, n in zip(picks, sizes, strict=True):
        if pick.size and pick.max() >= n:
            raise LanguageError(f"Index {pick.max() + 1} is beyond the {n} elements", position, "INDEX")
    if len(picks) == 2:
        return simplify(array[np.ix_(*picks)])
    flat = array.ravel(order="F")[picks[0]]
    # A vector keeps its direction; v(:) is a column.
    column = arguments[0][0] == "colon" or (array.shape[1] == 1 and array.shape[0] != 1)
    return simplify(flat.reshape(-1, 1) if column else flat.reshape(1, -1))
