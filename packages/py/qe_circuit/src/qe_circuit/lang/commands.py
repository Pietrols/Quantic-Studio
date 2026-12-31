"""Commands of the window beyond the elementwise functions. Names follow common use, so that a script is easy to read."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
from scipy import integrate, linalg, optimize

from qe_circuit import design
from qe_circuit.design import methods
from qe_circuit.design.analysis import _start_phase  # noqa: F401
from qe_circuit.design.linear import LTI, pade
from qe_circuit.measure import step_info

from .evaluate import FUNCTIONS, LanguageError, _count, is_matrix, matrix, numeric, simplify
from .session import Handle, Multi, display, number

TABLE = {}


@dataclass(frozen=True)
class Command:
    usage: str
    help: str
    run: Callable


def command(usage, text):
    def add(function):
        TABLE[usage.split("(")[0].split("=")[-1].strip()] = Command(usage, text, function)
        return function
    return add


def simple(name, usage, text, function):
    TABLE[name] = Command(usage, text, lambda session, wanted, *a: function(*a))


def vec(value):
    return np.ravel(matrix(numeric(value)), order="F")


def real(value):
    v = numeric(value)
    if is_matrix(v) or isinstance(v, complex):
        raise LanguageError("Expected one real number")
    return float(v)


def mat(value):
    return np.asarray(matrix(numeric(value)), dtype=complex if np.iscomplexobj(value) else float)


def system(value):
    if isinstance(value, LTI):
        return value
    return design.ss(np.zeros((0, 0)), np.zeros((0, mat(value).shape[1])), np.zeros((mat(value).shape[0], 0)), mat(value)) if is_matrix(value) else design.tf([real(value)], [1.0])


def text(value):
    if not isinstance(value, str):
        raise LanguageError("Expected a text")
    return value


# ---- matrices ------------------------------------------------------------------------------------------------------------------------


@command("size(x)", "rows and columns; size(x, 1) gives the rows")
def _size(session, wanted, x, which=None):
    r, c = matrix(x).shape if not isinstance(x, (LTI, str)) else ((1, len(x)) if isinstance(x, str) else (x.outputs, x.inputs))
    if which is not None:
        return float((r, c)[int(real(which)) - 1])
    return Multi((float(r), float(c))) if wanted > 1 else np.array([[r, c]], dtype=float)


simple("inv", "inv(a)", "inverse of a matrix or system", lambda a: a.inverse() if isinstance(a, LTI) else _solve(mat(a), np.eye(len(mat(a)))))
simple("det", "det(a)", "determinant", lambda a: np.linalg.det(mat(a)))
simple("rank", "rank(a)", "rank", lambda a: float(np.linalg.matrix_rank(mat(a))))
simple("trace", "trace(a)", "sum of the diagonal", lambda a: np.trace(mat(a)))
simple("norm", "norm(x)", "length of a vector, largest singular value of a matrix", lambda a: np.linalg.norm(vec(a)) if 1 in matrix(a).shape else np.linalg.norm(mat(a), 2))
simple("cond", "cond(a)", "condition number", lambda a: np.linalg.cond(mat(a)))
simple("expm", "expm(a)", "matrix exponential", lambda a: linalg.expm(mat(a)))
simple("kron", "kron(a, b)", "Kronecker product", lambda a, b: np.kron(mat(a), mat(b)) if mat(a).size * mat(b).size <= 4_000_000 else _large())
simple("diag", "diag(x)", "diagonal matrix of a vector, or the diagonal of a matrix", lambda a: np.diag(vec(a)) if 1 in matrix(a).shape else np.diag(mat(a)).reshape(-1, 1))
simple("poly", "poly(x)", "polynomial with these roots, or the characteristic polynomial of a matrix", lambda a: np.atleast_1d(np.poly(vec(a) if 1 in matrix(a).shape else mat(a))).reshape(1, -1))
simple("roots", "roots(p)", "roots of a polynomial, highest power first", lambda p: np.roots(vec(p)).reshape(-1, 1))
simple("polyval", "polyval(p, x)", "value of a polynomial", lambda p, x: np.polyval(vec(p), numeric(x)))
simple("conv", "conv(p, q)", "product of two polynomials", lambda p, q: np.polymul(vec(p), vec(q)).reshape(1, -1))
simple("polyfit", "polyfit(x, y, n)", "polynomial of degree n (at most 30) through points, least squares", lambda x, y, n: np.polyfit(vec(x), vec(y), _upto(n, 30)).reshape(1, -1))
simple("linspace", "linspace(a, b, n)", "n values from a to b, 100 without n", lambda a, b, n=100.0: np.linspace(real(a), real(b), _limit(n)).reshape(1, -1))
simple("logspace", "logspace(a, b, n)", "n values from 10^a to 10^b, 50 without n", lambda a, b, n=50.0: np.logspace(real(a), real(b), _limit(n)).reshape(1, -1))
simple("cumsum", "cumsum(v)", "running sum", lambda v: _like(v, np.cumsum(vec(v))))
simple("diff", "diff(v)", "differences of neighbours", lambda v: _like(v, np.diff(vec(v))))
simple("trapz", "trapz(t, y)", "area below points", lambda t, y: np.trapezoid(vec(y), vec(t)))
simple("interp1", "interp1(x, y, xi)", "values on straight lines between points", lambda x, y, xi: np.interp(numeric(xi), vec(x), vec(y), left=np.nan, right=np.nan))
simple("std", "std(v)", "standard deviation (n - 1)", lambda v: np.std(vec(v), ddof=1))
simple("any", "any(v)", "true when one element is not zero", lambda v: bool(np.any(vec(v))))
simple("all", "all(v)", "true when no element is zero", lambda v: bool(np.all(vec(v))))
simple("find", "find(v)", "indices of the elements that are not zero", lambda v: _like(v, np.flatnonzero(vec(v)) + 1.0))
simple("isempty", "isempty(x)", "true for a matrix without elements", lambda x: matrix(x).size == 0)
simple("reshape", "reshape(x, r, c)", "same elements in r rows and c columns", lambda x, r, c: vec(x).reshape(_count(r), _count(c), order="F"))
simple("repmat", "repmat(x, r, c)", "copies side by side", lambda x, r, c: np.tile(mat(x), (_count(r), _count(c))) if mat(x).size * _count(r) * _count(c) <= 4_000_000 else _large())
simple("num2str", "num2str(x)", "a number as text", lambda x, d=5.0: number(numeric(x), _count(d)) if not is_matrix(x) else "  ".join(number(v, _count(d)) for v in (vec(x) if matrix(x).size <= 10_000 else _large())))


def _limit(n):
    return _count(n) if _count(n) <= 4_000_000 else _large()


def _large():
    raise LanguageError("The result would have more than 4000000 elements")


def _solve(a, b):
    from .evaluate import solve
    return solve(a, b)


def _upto(n, limit):
    if _count(n) > limit:
        raise LanguageError(f"The order may be at most {limit}")
    return _count(n)


def _few(w):
    if w is not None and matrix(w).size > 20_000:
        raise LanguageError("At most 20000 frequencies or gains")
    return vec(w).real if w is not None else None


def _like(v, values):
    return values.reshape(-1, 1) if matrix(v).shape[1] == 1 and matrix(v).shape[0] > 1 else values.reshape(1, -1)


@command("eig(a)", "eigenvalues; [v, d] = eig(a) also gives the vectors")
def _eig(session, wanted, a):
    if wanted > 1:
        d, v = np.linalg.eig(mat(a))
        return Multi((simplify(v), simplify(np.diag(d))))
    return np.linalg.eigvals(mat(a)).reshape(-1, 1)


@command("sort(v)", "ascending order; [s, i] = sort(v) also gives the old places")
def _sort(session, wanted, v):
    order = np.argsort(vec(v), kind="stable")
    return Multi((simplify(_like(v, vec(v)[order])), simplify(_like(v, order + 1.0)))) if wanted > 1 else _like(v, vec(v)[order])


for _name in ("max", "min"):
    def _extreme(session, wanted, x, y=None, _name=_name):
        if wanted > 1:
            v = vec(x)
            k = int(v.argmax() if _name == "max" else v.argmin())
            return Multi((simplify(v[k]), float(k + 1)))
        return FUNCTIONS[_name](x) if y is None else FUNCTIONS[_name](x, y)
    TABLE[_name] = Command(f"{_name}(v)", f"{'greatest' if _name == 'max' else 'least'} element; [m, i] = {_name}(v) also gives its place; {_name}(a, b) by element", _extreme)


# ---- text ------------------------------------------------------------------------------------------------------------------------------


@command("disp(x)", "shows a value without its name")
def _disp(session, wanted, x):
    session.write(x if isinstance(x, str) else display("", x).removeprefix(" = ").removeprefix(" =\n"))


@command("fprintf(form, ...)", "writes numbers in a form such as '%6.3f'")
def _fprintf(session, wanted, form, *values):
    session.write(_format(form, values))


@command("sprintf(form, ...)", "the same as a text")
def _sprintf(session, wanted, form, *values):
    return _format(form, values)


def _format(form, values):
    import re
    form = text(form).replace("\\n", "\n").replace("\\t", "\t")
    flat = [v for x in values for v in ([x] if isinstance(x, str) else vec(x).tolist())]
    places = re.findall(r"%[-+ 0#]?\d{0,3}(?:\.\d{1,2})?[dfgesi%]", form)
    need = [p for p in places if p != "%%"]
    out, k, size = [], 0, 0
    while True:
        def put(match):
            nonlocal k
            p = match[0]
            if p == "%%":
                return "%"
            if k >= len(flat):
                return ""
            v, k = flat[k], k + 1
            if p[-1] == "s":
                return p % (v if isinstance(v, str) else number(v))
            if isinstance(v, (str, complex)):
                raise LanguageError("The form wants a real number")
            if p[-1] in "di":
                return p % int(v) if math.isfinite(v) and v == int(v) else (p[:-1] + "g") % v
            return p % v
        out.append(re.sub(r"%[-+ 0#]?\d{0,3}(?:\.\d{1,2})?[dfgesi%]", put, form))
        size += len(out[-1])
        if size > 200_000:
            raise LanguageError("The text becomes too long")
        if not need or k >= len(flat):
            return "".join(out)


@command("error(text)", "stops the program with a message")
def _error(session, wanted, message, *values):
    raise LanguageError(_format(message, values), code="PROGRAM_ERROR")


@command("who", "lists the variables")
def _who(session, wanted):
    session.write("\n".join(f"{k}: {_kind(v)}" for k, v in sorted(session.scope.items())) or "no variables")


def _kind(v):
    if isinstance(v, LTI):
        return f"system with {v.order} states"
    if isinstance(v, str):
        return "text"
    if isinstance(v, dict):
        return "structure with " + ", ".join(v)
    if isinstance(v, Handle):
        return "function"
    return f"{matrix(v).shape[0]} by {matrix(v).shape[1]}"


@command("clear", "forgets all variables, or the named ones: clear('a')")
def _clear(session, wanted, *names):
    for n in names or list(session.scope):
        session.scope.pop(text(n), None)


@command("help", "lists the commands; help('step') explains one")
def _help(session, wanted, name=None):
    if name is None:
        session.write("Commands: " + ", ".join(sorted(TABLE)) + "\nFunctions of elements: " + ", ".join(sorted(set(FUNCTIONS) - set(TABLE))))
    elif text(name) in TABLE:
        session.write(f"{TABLE[name].usage}: {TABLE[name].help}")
    else:
        session.write(f"{name}: a function of elements" if name in FUNCTIONS else f"There is no command {name!r}")


# ---- functions of functions ----------------------------------------------------------------------------------------------------------------


def _callable(session, f):
    if not isinstance(f, Handle):
        raise LanguageError("Expected a function such as @(x) x^2 - 2")

    def run(*values):
        out = session.call_handle(f, [simplify(np.asarray(v)) for v in values], (1, 1))
        return numeric(out)
    return run


@command("fzero(f, x)", "a zero of f near x, or between [a b]")
def _fzero(session, wanted, f, start):
    run = _callable(session, f)
    v = vec(start)
    if len(v) == 1:
        a = b = float(v[0])
        width = max(0.02 * abs(a), 0.02)
        for _ in range(60):
            a, b, width = float(v[0]) - width, float(v[0]) + width, width * 1.5
            if real(run(a)) * real(run(b)) <= 0:
                break
        else:
            raise LanguageError("No change of sign was found near the start")
    else:
        a, b = map(float, v)
    return optimize.brentq(lambda x: real(run(x)), a, b, xtol=1e-13)


@command("integral(f, a, b)", "area below f from a to b")
def _integral(session, wanted, f, a, b):
    run = _callable(session, f)
    return integrate.quad(lambda x: real(run(x)), real(a), real(b), epsabs=1e-11, epsrel=1e-10, limit=200)[0]


# ---- linear systems --------------------------------------------------------------------------------------------------------------------------

simple("tf", "tf(num, den, dt)", "system from two polynomials, highest power first; tf('s') is the variable s", lambda n, d=None, dt=0.0: _tf(n, d, dt))
simple("zpk", "zpk(z, p, k)", "system from zeros, poles and gain", lambda z, p, k, dt=0.0: design.zpk(vec(z), vec(p), real(k), real(dt)))
simple("ss", "ss(a, b, c, d, dt)", "system in state space, or the state space of a system", lambda a, b=None, c=None, d=0.0, dt=0.0: LTI(a.a, a.b, a.c, a.d, a.dt, a.delay) if b is None else design.ss(mat(a), mat(b), mat(c), mat(d) if is_matrix(d) else real(d), real(dt)))
simple("feedback", "feedback(g, h, sign)", "closed loop; negative feedback without sign", lambda g, h=1.0, sign=-1.0: design.feedback(system(g), system(h), int(real(sign))))
simple("series", "series(g, h)", "first g, then h", lambda g, h: design.series(system(g), system(h)))
simple("parallel", "parallel(g, h)", "sum of both outputs", lambda g, h: design.parallel(system(g), system(h)))
simple("minreal", "minreal(g)", "without hidden states and cancelled poles", lambda g: system(g).minimal())
simple("pole", "pole(g)", "poles", lambda g: system(g).poles().reshape(-1, 1))
simple("zero", "zero(g)", "zeros", lambda g: system(g).zeros().reshape(-1, 1))
simple("dcgain", "dcgain(g)", "final value of a unit step", lambda g: system(g).dc_gain())
simple("isstable", "isstable(g)", "true when every pole is stable", lambda g: system(g).stable())
simple("evalfr", "evalfr(g, s)", "value at one complex s", lambda g, s: system(g).at(complex(numeric(s))))
simple("freqresp", "freqresp(g, w)", "complex values at frequencies in rad/s", lambda g, w: _like(w, design.frequency_response(system(g), _few(w))))
simple("bandwidth", "bandwidth(g)", "frequency at which 3 dB are lost", lambda g: _some(design.bandwidth(system(g)), "The system has no bandwidth"))
simple("c2d", "c2d(g, T, method)", "sampled system; 'zoh' or 'tustin'", lambda g, t, how="zoh": design.c2d(system(g), real(t), text(how)))
simple("d2c", "d2c(g, method)", "continuous system of a sampled one", lambda g, how="zoh": design.d2c(system(g), text(how)))
simple("pade", "pade(T, n)", "system of order n close to a dead time T", lambda t, n=3.0: pade(real(t), _upto(n, 20)))
simple("delayed", "delayed(g, T)", "the system with a dead time, kept exact", lambda g, t: LTI(system(g).a, system(g).b, system(g).c, system(g).d, system(g).dt, system(g).delay + real(t), polynomials=system(g)._polynomials))
simple("ctrb", "ctrb(a, b)", "controllability matrix [B, AB, ...]", lambda a, b: np.hstack([np.linalg.matrix_power(mat(a), k) @ mat(b) for k in range(len(mat(a)))]))
simple("obsv", "obsv(a, c)", "observability matrix [C; CA; ...]", lambda a, c: np.vstack([mat(c) @ np.linalg.matrix_power(mat(a), k) for k in range(len(mat(a)))]))


def _some(value, message):
    if value is None:
        raise LanguageError(message)
    return value


def _tf(num, den, dt):
    if isinstance(num, LTI) and den is None:
        return design.tf(*num.polynomials(), num.dt, num.delay)
    if isinstance(num, str):
        if num not in ("s", "z"):
            raise LanguageError("Use tf('s'), or tf('z', [], T)")
        from qe_circuit.design.linear import _Improper
        return _Improper([1.0, 0.0], [1.0], real(dt) if num == "z" else 0.0)
    if den is None:
        raise LanguageError("A denominator is needed")
    return design.tf(vec(num), vec(den), real(dt))


@command("tfdata(g)", "[num, den] = tfdata(g)")
def _tfdata(session, wanted, g):
    return Multi(simplify(p.reshape(1, -1)) for p in system(g).polynomials())


@command("ssdata(g)", "[a, b, c, d] = ssdata(g)")
def _ssdata(session, wanted, g):
    g = system(g)
    return Multi(simplify(m) for m in (g.a, g.b, g.c, g.d))


def _paths(g, y):
    if y.ndim == 1:
        return [("y", y)]
    return [(f"u{j + 1} to y{i + 1}", y[:, i, j]) for i in range(g.outputs) for j in range(g.inputs)]


def _response(name, title, function):
    @command(f"{name}(g, stop)", f"{title} as a plot; [y, t] = {name}(g) gives the numbers")
    def run(session, wanted, g, stop=None):
        g = system(g)
        t, y = function(g, None if stop is None else real(stop))
        if wanted:
            return Multi((simplify(y.reshape(-1, 1) if y.ndim == 1 else y.reshape(len(y), -1)), simplify(t.reshape(-1, 1))))
        session.plot(title, [(label, np.column_stack([t, v]).tolist()) for label, v in _paths(g, y)], x_label="t in s")


_response("step", "Step response", design.step)
_response("impulse", "Impulse response", design.impulse)


@command("bode(g, w)", "size in dB and phase as plots; [m, p, w] = bode(g) gives size, degrees and frequency")
def _bode(session, wanted, g, w=None):
    _few(w)
    w, size, phase = design.bode(system(g), None if w is None else vec(w).real)
    if wanted:
        return Multi(simplify(v.reshape(-1, 1)) for v in (10 ** (size / 20), phase, w))
    session.plot("Bode plot: size", [("size", np.column_stack([w, size]).tolist())], x_label="w in rad/s", y_label="dB", log_x=True)
    session.plot("Bode plot: phase", [("phase", np.column_stack([w, phase]).tolist())], x_label="w in rad/s", y_label="degrees", log_x=True)


@command("nyquist(g)", "curve of g(jw) as a plot; [re, im, w] = nyquist(g) gives the numbers")
def _nyquist(session, wanted, g, w=None):
    _few(w)
    w, h, _ = design.nyquist(system(g), None if w is None else vec(w).real)
    if wanted:
        return Multi(simplify(v.reshape(-1, 1)) for v in (h.real, h.imag, w))
    near = np.abs(h) < 20
    session.plot("Nyquist curve", [("w > 0", np.column_stack([h.real, h.imag])[near].tolist()), ("w < 0", np.column_stack([h.real, -h.imag])[near].tolist()), ("-1", [[-1.02, 0], [-0.98, 0]])], x_label="real part", y_label="imaginary part")


@command("nichols(g)", "size in dB over phase in degrees as a plot; [m, p, w] = bode(g) gives the numbers")
def _nichols(session, wanted, g, w=None):
    _, size, phase = design.bode(system(g), _few(w))
    session.plot("Nichols chart", [("g(jw)", np.column_stack([phase, size]).tolist()), ("-1", [[-181, 0], [-179, 0]])], x_label="phase in degrees", y_label="dB")


@command("rlocus(g)", "closed-loop poles for a growing gain; [r, k] = rlocus(g) gives the numbers")
def _rlocus(session, wanted, g, k=None):
    _few(k)
    gains, branches = design.root_locus(system(g), None if k is None else vec(k).real)
    if wanted:
        return Multi((simplify(branches.T), simplify(gains.reshape(1, -1))))
    session.plot("Root locus", [(f"branch {j + 1}", np.column_stack([b.real, b.imag]).tolist()) for j, b in enumerate(branches.T)], x_label="real part", y_label="imaginary part")


@command("margin(g)", "[gm, pm, wg, wp] = margin(g): factor, degrees and their frequencies; without results a table of all crossings")
def _margin(session, wanted, g):
    s = design.margins(system(g))
    if wanted:
        gm = min(s["gain_margins"], key=lambda m: abs(m["margin_db"]), default={"margin": math.inf, "frequency": math.nan})
        return Multi((gm["margin"], math.inf if s["phase_margin_deg"] is None else s["phase_margin_deg"], gm["frequency"], math.nan if s["gain_crossover"] is None else s["gain_crossover"]))
    rows = [f"gain margin {number(m['margin'])} ({number(m['margin_db'])} dB) at {number(m['frequency'])} rad/s" for m in s["gain_margins"]]
    rows += [f"phase margin {number(m['margin_deg'])} deg at {number(m['frequency'])} rad/s" for m in s["phase_margins"]]
    session.write("\n".join([*(rows or ["no crossing"]), f"least distance to -1: {number(s['modulus_margin'])}", f"closed loop: {dict(stable='stable', limit='at the limit of stability, not stable', unstable='NOT stable')[s['closed_loop_state']]}"]))


@command("stepinfo(g)", "overshoot, rise and settling time of a unit step")
def _stepinfo(session, wanted, g, stop=None):
    g = system(g)
    t, y = design.step(g, None if stop is None else real(stop), 20001)
    if y.ndim != 1:
        raise LanguageError("One path is needed")
    return {k: v if v is not None else math.nan for k, v in step_info(t, y, float(g.dc_gain()) if g.stable() else None, 0.0).items()}


@command("damp(g)", "[wn, z, p] = damp(g): natural frequency, damping and pole")
def _damp(session, wanted, g):
    g = system(g)
    p = g.poles()
    s = np.log(p) / g.dt if g.dt else p
    w = np.abs(s)
    z = np.where(w > 0, -s.real / np.where(w > 0, w, 1), 1.0)
    if wanted:
        return Multi(simplify(v.reshape(-1, 1)) for v in (w, z, p))
    session.write("\n".join(f"pole {number(simplify(a))}: wn {number(b)} rad/s, damping {number(c)}" for a, b, c in zip(p, w, z, strict=True)) or "no poles")


# ---- design ------------------------------------------------------------------------------------------------------------------------------------

simple("place", "place(a, b, p)", "K that puts the poles of A - B K at p", lambda a, b, p: methods.place(mat(a), mat(b), vec(p))["K"])
simple("observer", "observer(a, c, p)", "L that puts the poles of A - L C at p", lambda a, c, p: methods.observer(mat(a), mat(c), vec(p))["L"])


def _riccati(name, function, first, text_):
    @command(f"{name}(a, {'b' if first == 'K' else 'c'}, q, r)", text_)
    def run(session, wanted, a, b, q, r, dt=0.0):
        p = function(mat(a), mat(b), mat(q), mat(r), real(dt))
        return Multi((simplify(p[first]), simplify(p["S" if first == "K" else "P"]), simplify(p["poles"].reshape(-1, 1))))


_riccati("lqr", methods.lqr, "K", "[K, S, p] = lqr(a, b, q, r): least cost of x'Qx + u'Ru; a sample time as fifth value for a sampled system")
_riccati("lqe", methods.kalman, "L", "[L, P, p] = lqe(a, c, q, r): Kalman gain for noise densities q and r")


@command("ultimate(g)", "[ku, tu] = ultimate(g): gain at which the loop swings, and its period")
def _ultimate(session, wanted, g):
    return Multi(methods.ultimate(system(g)))


@command("pidtune(g, rule, kind)", "PID values by a rule: 'zn', 'znstep', 'lambda', 'simc' or 'amigo'; kind 'P', 'PI' or 'PID'")
def _pidtune(session, wanted, g, rule="amigo", kind="PI"):
    g, rule, kind = system(g), text(rule), text(kind)
    if rule == "zn":
        p = methods.ziegler_nichols_frequency(*methods.ultimate(g), kind)
    else:
        r = methods.reaction_curve(g)
        if rule == "znstep":
            p = methods.ziegler_nichols_step(r["a"], r["L"], kind)
        elif "tau" not in r:
            raise LanguageError("The rule needs a process that settles")
        elif rule in ("lambda", "amigo"):
            p = {"lambda": methods.lambda_tuning, "amigo": methods.amigo}[rule](r["gain"], r["tau"], r["theta"], kind=kind)
        elif rule == "simc":
            p = methods.simc(r["gain"], r["tau"], r["theta"])
        else:
            raise LanguageError(f"Unknown rule {rule!r}")
    session.write("\n".join([p.method + ", " + p.source, *(f"  {w['equation']}: {w['substituted']}: {w['result']}" for w in p.working), *(f"  Note: {n}" for n in p.notes)]))
    return dict(p.values)


@command("pid(K, Ti, Td, N)", "controller K (1 + 1/(Ti s) + Td s/(1 + s Td/N)) as a system")
def _pid(session, wanted, k, ti=math.inf, td=0.0, n=10.0):
    if isinstance(k, dict):
        k, ti, td = k["K"], k["Ti"], k["Td"]
    return methods.pid_system(real(k), real(ti), real(td), real(n))


@command("lead(g, pm, w)", "lead compensator for a phase margin at a crossover")
def _lead(session, wanted, g, pm, w):
    return methods.lead(system(g), real(pm), real(w))["system"]


@command("lag(g, pm, k)", "lag compensator for a phase margin and an error constant")
def _lag(session, wanted, g, pm, k):
    return methods.lag(system(g), real(pm), real(k))["system"]


@command("plot(x, y, ...)", "curves of points; plot(y) counts from 1")
def _plot(session, wanted, *data):
    curves = []
    data = list(data)
    if len(data) == 1:
        data = [np.arange(1.0, matrix(data[0]).size + 1).reshape(1, -1), data[0]]
    if len(data) % 2 or not data:
        raise LanguageError("Pairs x, y are needed")
    for k in range(0, len(data), 2):
        x, y = vec(data[k]).real, vec(data[k + 1]).real
        if len(x) != len(y):
            raise LanguageError(f"{len(x)} values of x and {len(y)} of y")
        curves.append((f"curve {k // 2 + 1}", np.column_stack([x, y]).tolist()))
    session.plot("Plot", curves, x_label="x")


# ---- drawn models ----------------------------------------------------------------------------------------------------------------------------------


def _model(session, name):
    if text(name) not in session.models:
        raise LanguageError(f"No model {name!r} was given to this window; there are: {', '.join(session.models) or 'none'}")
    return session.models[name]


@command("linearise(model, input, output)", "linear model between two lines of a drawn model; a fourth name is the line to cut open")
def _linearise(session, wanted, name, source, sink, cut=None):
    from qe_circuit.design.linearise import linearise
    found = linearise(_model(session, name), text(source), text(sink), open_at=() if cut is None else (text(cut),))
    for note in found.notes:
        session.write("Note: " + note)
    g = found.system
    return design.tf(*g.polynomials()) if g.siso and g.order <= 12 else g


@command("sim(model)", "[t, y] = sim(model): runs a drawn model; without results it plots what the scopes show")
def _sim(session, wanted, name, *changes):
    import copy

    from qe_circuit.compile import compile_model
    from qe_circuit.engine import Engine, Run
    model = copy.deepcopy(_model(session, name))
    if len(changes) % 2:
        raise LanguageError("Changes come in pairs: a parameter name and its value")
    known = {p["name"]: p for p in model.get("parameters", [])}
    for key, value in zip(changes[::2], changes[1::2], strict=True):
        if text(key) not in known:
            raise LanguageError(f"The model has no parameter {key!r}; it has: {', '.join(known) or 'none'}")
        known[key]["value"] = real(value)
        known[key].pop("unit", None)
    ir = compile_model(model)
    slots, rows = [r["signal"] for r in ir["record"]], []

    def emit(t, y):
        rows.append([t, *(v for i in slots for v in np.atleast_1d(y[i]))])
        if len(rows) * len(rows[0]) > 4_000_000:
            _large()

    def progress(share):
        session.count((1, 1), 64)
        return True
    Run(Engine(ir), ir["solver"], emit, progress).run()
    data = np.array(rows)
    if wanted:
        return Multi((simplify(data[:, [0]]), simplify(data[:, 1:])))
    from qe_circuit.study import columns
    session.plot(model["name"], [(c["label"], data[:, [0, k]].tolist()) for k, c in enumerate(columns(ir), 1)], x_label="t in s")
