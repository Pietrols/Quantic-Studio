"""Numbers behind the plots of a linear system (WP-6.17)."""
from __future__ import annotations

import math

import numpy as np
from scipy import linalg, optimize

from qe_circuit.arguments import number, whole

from .linear import LTI, fault, takes, tick

MAX_SAMPLES, MAX_VALUES = 200_000, 4_000_000


def _features(g):
    """Frequencies of the poles and zeros, in rad/s."""
    roots = np.concatenate([g.poles(), g.zeros() if g.siso else np.empty(0)])
    if g.dt:
        roots = roots[np.abs(roots) > 1e-12]
        roots = np.log(roots) / g.dt
    size = np.abs(roots)
    return size[size > 1e-9 * max(size.max(), 1e-300)] if size.size else size, roots


@takes(g="system", points="whole")
def frequencies(g, points=400):
    """A range that shows every pole and zero, denser around the sharp ones."""
    if not 2 <= points <= MAX_SAMPLES:
        fault(f"The number of frequencies must be 2 to {MAX_SAMPLES}", "ARGUMENT")
    size, roots = _features(g)
    low, high = (size.min() / 100, size.max() * 100) if size.size else (0.01, 100.0)
    if g.delay:
        high = max(high, 20 / g.delay)
        low = min(low, 0.01 / g.delay)
    top = math.pi / g.dt if g.dt else math.inf
    low, high = min(low, top / 1000 if g.dt else low), min(high, top)
    w = [np.geomspace(low, high, points)]
    for r in roots:
        width = max(abs(r.real), 1e-6 * abs(r))
        if abs(r.imag) > 3 * width:            # lightly damped: a peak or a notch
            w.append(abs(r.imag) + width * np.linspace(-5, 5, 41))
    w = np.unique(np.concatenate(w))
    return w[(w > 0) & (w <= (top * (1 - 1e-12) if g.dt else high))]


@takes(g="system", w="reals")
def frequency_response(g, w):
    """Complex values at the frequencies w in rad/s: one array, or [k, output, input] for a system with several paths."""
    w = np.atleast_1d(np.asarray(w, dtype=float))
    s = np.exp(1j * w * g.dt) if g.dt else 1j * w
    if g._polynomials:
        with np.errstate(all="ignore"):
            h = np.polyval(g._polynomials[0], s) / np.polyval(g._polynomials[1], s)
    else:
        h = np.array([g._at(v) for v in s])
    if g.delay:
        shift = np.exp(-1j * w * g.delay)
        h = h * (shift if h.ndim == 1 else shift[:, None, None])
    return h[:, 0, 0] if h.ndim == 3 and g.siso else h


@takes(g="system", w="reals")
def bode(g, w=None):
    """Frequencies, size in dB and phase in degrees. The phase is continuous and starts where the low-frequency behaviour puts it."""
    g.need_siso("A Bode plot")
    w = frequencies(g) if w is None else np.ravel(w)
    if not w.size or w.min() <= 0:
        fault("A Bode plot needs frequencies above 0", "ARGUMENT")
    h = frequency_response(g, w)
    if not np.isfinite(h).all():
        fault(f"The response has no value at {w[~np.isfinite(h)][0]:.6g} rad/s: a pole lies there, or the numbers leave their range", "NOT_COMPUTABLE")
    phase = np.degrees(np.unwrap(np.angle(h)))
    phase += 360 * round((_start_phase(g, w[0]) - phase[0]) / 360)
    with np.errstate(divide="ignore"):
        return w, 20 * np.log10(np.abs(h)), phase


def _start_phase(g, w):
    """Sum of the angles of all factors, which has no jumps of 360 degrees."""
    if g.dt:
        s = np.exp(1j * w * g.dt)
    else:
        s = 1j * w
    num, den = g.polynomials()
    lead = num[0] if num.any() else 1.0
    angle = 0.0 if lead > 0 else -180.0

    def of(root):
        a = math.degrees(np.angle(s - root))
        # A root in the right half counts from 180 degrees downwards, so that it starts at zero phase together with its sign.
        return a
    z, p = np.roots(num), np.roots(den)
    angle += sum(map(of, z)) - sum(map(of, p))
    # Each root in the right half brings a sign with it: take the turn nearest to the usual reading.
    right = sum(1 for r in z if (abs(r) > 1 if g.dt else r.real > 0)) - sum(1 for r in p if (abs(r) > 1 if g.dt else r.real > 0))
    return angle if right <= 0 else angle - 360 * (right // 2)


@takes(loop="system")
def margins(loop):
    """Every crossing of an open loop and what it means for the closed one.

    Gain margin: factor on the gain that brings the loop to -1. Phase margin: angle left at the frequency where the size is 1.
    A loop can have several of each, and with an unstable open loop a margin below 1 (the gain may not fall) is normal. So all are
    listed, `closed_loop_stable` is computed from the poles and not from the margins, and `modulus_margin` is the least distance to -1.
    """
    loop.need_siso("A stability margin")
    w = frequencies(loop, 3000)
    if loop.dt:
        w = np.append(w, math.pi / loop.dt)

    def value(x):
        return complex(frequency_response(loop, x)[0])
    h = frequency_response(loop, w)
    good = np.isfinite(h)
    w, h = w[good], h[good]
    gains, phases = [], []
    size = np.log(np.maximum(np.abs(h), 1e-300))
    for k in np.flatnonzero(size[:-1] * size[1:] < 0):
        x = optimize.brentq(lambda v: math.log(max(abs(value(v)), 1e-300)), w[k], w[k + 1], xtol=1e-14 * w[k + 1], rtol=1e-14)
        angle = math.degrees(np.angle(value(x)))
        margin = angle + 180 if angle <= 0 else angle - 180     # from -180 to 180
        phases.append({"frequency": x, "margin_deg": margin, "delay_margin_s": math.radians(margin % 360) / x})
    for k in np.flatnonzero(h.imag[:-1] * h.imag[1:] < 0):
        if h.real[k] > 0 and h.real[k + 1] > 0:
            continue
        x = optimize.brentq(lambda v: value(v).imag, w[k], w[k + 1], xtol=1e-14 * w[k + 1], rtol=1e-14)
        v = value(x).real
        if v < 0 and abs(value(x)) < 1e12:
            gains.append({"frequency": x, "margin": -1 / v, "margin_db": 20 * math.log10(-1 / v)})
    if loop.dt and h[-1].real < 0 and abs(h[-1].imag) < 1e-9 * abs(h[-1]):   # a sampled loop may end on the negative axis
        gains.append({"frequency": float(w[-1]), "margin": -1 / h[-1].real, "margin_db": 20 * math.log10(-1 / h[-1].real)})
    distance = np.abs(1 + h)
    k = int(distance.argmin())
    if 0 < k < len(w) - 1:
        best = optimize.minimize_scalar(lambda v: abs(1 + value(v)), bounds=(w[k - 1], w[k + 1]), method="bounded", options={"xatol": 1e-10 * w[k]})
        nearest, at = float(best.fun), float(best.x)
    else:
        nearest, at = float(distance[k]), float(w[k])
    with np.errstate(all="ignore"):
        rest = complex(frequency_response(loop, 0.0)[0])
    if np.isfinite(rest) and abs(1 + rest) < nearest:       # the curve begins at w = 0, below the first frequency of the list
        nearest, at = abs(1 + rest), 0.0
    state = closed_loop_state(loop)
    first = min(phases, key=lambda m: abs(m["margin_deg"]), default=None)
    near = min(gains, key=lambda m: abs(m["margin_db"]), default=None)
    return {"gain_margins": gains, "phase_margins": phases, "gain_margin_db": near and near["margin_db"], "phase_margin_deg": first and first["margin_deg"],
            "phase_crossover": near and near["frequency"], "gain_crossover": first and first["frequency"], "modulus_margin": nearest, "modulus_frequency": at, "closed_loop_stable": state == "stable", "closed_loop_state": state}


@takes(loop="system")
def closed_loop_stable(loop):
    """True only when every pole of the closed loop is clearly inside the region of stability. A pole on its edge is not stable."""
    return closed_loop_state(loop) == "stable"


def _state(depth, scale):
    """depth: how far each pole lies inside the region, negative outside; scale: what counts as rounding is a trillionth of it."""
    if not len(depth) or depth.min() > 1e-12 * scale:
        return "stable"
    return "limit" if depth.min() >= -1e-9 * scale else "unstable"


@takes(loop="system")
def closed_loop_state(loop):
    """"stable", "limit" (a pole on the edge within rounding, a swing that neither grows nor dies) or "unstable".

    From the poles of the closed loop; with dead time from the Nyquist count of the open loop. A count is a rounded number and says nothing
    when the curve passes through -1, so that is looked for first.
    """
    if not loop.delay or loop.dt:
        g = loop
        if loop.dt and loop.delay:
            k = round(loop.delay / loop.dt)
            num, den = loop.polynomials()
            g = LTI(*_tf_parts(num, np.concatenate([den, np.zeros(k)])), loop.dt)
        num, den = g.polynomials()
        char = np.polyadd(den, num)
        if len(num) == len(den) and abs(char[0]) <= 1e-12 * max(abs(den[0]), abs(num[0])):
            fault("The closed loop has no solution or infinitely many: 1 + D = 0, so there is nothing whose stability could be told", "ALGEBRAIC_LOOP_NONE")
        roots = np.roots(char)
        return _state(1 - np.abs(roots), 1.0) if loop.dt else _state(-roots.real, max(1.0, np.abs(roots).max(initial=0)))
    p = loop.poles()
    scale = max(1.0, np.abs(p).max(initial=0))
    unstable = int(np.sum(p.real > 1e-9 * scale))
    count = encirclements(loop)
    if count > -unstable:            # a pole beyond the edge decides, wherever others lie
        return "limit" if count + unstable <= 2 and on_the_limit(loop) else "unstable"
    return "limit" if on_the_limit(loop) else "stable"


@takes(loop="system")
def on_the_limit(loop):
    """True when 1 + G(s) = 0 for an s on the imaginary axis, within rounding: the curve passes through -1.

    From every dip of |1 + G(jw)| Newton's method goes to the pole of the closed loop beside it. The place of that pole is told exactly.
    """
    num, den = loop.polynomials()
    dn, dd, wait = np.polyder(num), np.polyder(den), loop.delay
    p = loop.poles()
    scale = np.abs(np.concatenate([p, loop.zeros()])).max(initial=1.0)
    w = np.concatenate([[0.0], _dense(0.0, _top(loop, scale), loop)])

    def f(s):
        return np.polyval(den, s) + np.polyval(num, s) * np.exp(-s * wait)      # the numerator of 1 + G: no poles, the same zeros

    def slope(s):
        return np.polyval(dd, s) + (np.polyval(dn, s) - wait * np.polyval(num, s)) * np.exp(-s * wait)

    def size(s):
        return np.polyval(np.abs(den), abs(s)) + np.polyval(np.abs(num), abs(s))
    share = np.abs(f(1j * w)) / (np.polyval(np.abs(den), w) + np.polyval(np.abs(num), w))
    dips = [k for k in range(len(w)) if share[k] < 0.1 and share[k] <= share[max(k - 1, 0)] and share[k] <= share[min(k + 1, len(w) - 1)]]
    for k in dips:
        s = 1j * w[k]
        for _ in range(60):
            d = slope(s)
            if d == 0:
                break
            move = f(s) / d
            s -= move
            if abs(move) <= 1e-15 * max(abs(s), 1e-3 * scale):
                break
        near = abs(s - 1j * w[k]) <= 0.1 * max(w[k], scale)
        if near and abs(f(s)) <= 1e-12 * size(s) and abs(s.real) <= 1e-10 * max(abs(s), 1e-3 * scale):
            return True
    return False


def _top(loop, big):
    """A frequency beyond which a loop with dead time stays below 1/2."""
    top = big * 1e4
    if loop.delay:
        while abs(loop._at(1j * top)[0, 0]) > 0.5 and top < 1e12 * big:
            top *= 10
        if abs(loop._at(1j * top)[0, 0]) > 0.5:
            fault("The loop does not fall below 1 at high frequency, so a dead time makes it unstable or leaves the count open", "DEAD_TIME")
    return top


def _tf_parts(num, den):
    from .linear import tf
    g = tf(num, den)
    return g.a, g.b, g.c, g.d


@takes(loop="system")
def encirclements(loop):
    """Turns of the Nyquist curve around -1, clockwise positive: closed-loop poles in the right half minus those of the open loop.

    The path runs along the imaginary axis and passes poles on it on the right, on a small half circle.
    """
    p, z = loop.poles(), loop.zeros()
    size = np.abs(np.concatenate([p, z]))
    big = size.max(initial=1.0)
    small = size[size > 1e-9 * big].min(initial=big)
    on_axis = sorted({round(abs(r.imag), 12) for r in p if abs(r.real) <= 1e-9 * big})
    radius = 1e-4 * small
    top = _top(loop, big)
    edges, s = [0.0], []
    if on_axis and on_axis[0] == 0.0:
        s.append(radius * np.exp(1j * np.linspace(0, math.pi / 2, 400)))
        edges = [radius]
    for w0 in [w for w in on_axis if w > 0]:
        s.append(1j * _dense(edges[-1], w0 - radius, loop))
        s.append(1j * w0 + radius * np.exp(1j * np.linspace(-math.pi / 2, math.pi / 2, 400)))
        edges.append(w0 + radius)
    s.append(1j * _dense(edges[-1], top, loop))
    path = np.concatenate(s)
    num, den = loop.polynomials()

    def curve(s):
        return 1 + np.polyval(num, s) / np.polyval(den, s) * np.exp(-s * loop.delay)
    h = curve(path)
    # Close to -1 the direction turns within a tiny piece of the path. Points are added until no step turns by more than half a radian;
    # otherwise half a turn could be counted the wrong way round.
    for _ in range(60):
        wide = np.flatnonzero(np.abs(np.angle(h[1:] / h[:-1])) > 0.5)
        if not len(wide):
            break
        between = (path[wide] + path[wide + 1]) / 2
        path, h = np.insert(path, wide + 1, between), np.insert(h, wide + 1, curve(between))
    turned = np.unwrap(np.angle(h))
    # The lower half mirrors the upper one; at infinity a proper loop stands still.
    return int(round(-2 * (turned[-1] - turned[0]) / (2 * math.pi)))


def _dense(a, b, loop):
    a = max(a, 1e-12 * b)
    parts = [np.geomspace(a, b, 20000)]
    if loop.delay:
        parts.append(np.linspace(a, min(b, 2000 / loop.delay), 40000))
    for r in np.concatenate([loop.poles(), loop.zeros()]):
        width = max(abs(r.real), 1e-9 * abs(r))
        parts.append(abs(r.imag) + width * np.linspace(-50, 50, 2001))
    w = np.unique(np.concatenate(parts))
    return w[(w >= a) & (w <= b)]


@takes(loop="system", w="reals")
def nyquist(loop, w=None):
    """Frequencies and complex values for the upper half of the curve, with the count of turns for a continuous loop.

    The count is None for a sampled loop, and for a curve through -1, which turns around nothing.
    """
    w = frequencies(loop, 1000) if w is None else np.asarray(w, dtype=float)
    return w, frequency_response(loop, w), None if loop.dt or on_the_limit(loop) else encirclements(loop)


@takes(g="system")
def bandwidth(g):
    """First frequency at which the size is 3 dB (a factor of 1 / sqrt 2) below the value at zero frequency; None without one."""
    g.need_siso("A bandwidth")
    base = abs(g.dc_gain())
    if not math.isfinite(base) or base == 0:
        return None
    w = frequencies(g, 2000)
    size = np.abs(frequency_response(g, w)) - base / math.sqrt(2)
    k = np.flatnonzero((size[:-1] >= 0) & (size[1:] < 0))
    if not k.size:
        return None
    return float(optimize.brentq(lambda v: abs(complex(frequency_response(g, v)[0])) - base / math.sqrt(2), w[k[0]], w[k[0] + 1]))


@takes(loop="system", gains="reals")
def root_locus(loop, gains=None):
    """Closed-loop poles of k * loop with negative feedback. Returns gains and an array [gain, branch] that follows each pole."""
    loop.need_siso("A root locus")
    if loop.delay:
        fault("A root locus with dead time has infinitely many branches; use pade first", "DEAD_TIME")
    num, den = loop.polynomials()
    if gains is None:
        p, z = loop.poles(), loop.zeros()
        s = np.concatenate([p, z])
        centre, size = s.mean(), max(np.abs(s - s.mean()).max(initial=0), np.abs(s).max(initial=0), 1.0)
        test = centre + 3 * size * np.exp(1j * np.linspace(0, math.pi, 50))
        k_max = np.max(np.abs(np.polyval(den, test)) / np.maximum(np.abs(np.polyval(num, test)), 1e-300))
        gains = np.concatenate([[0.0], np.geomspace(k_max * 1e-5, k_max, 400)])
        b = breakaway(loop)
        gains = np.unique(np.concatenate([gains, [k for _, k in b]]))
    gains = np.ravel(gains)
    out = np.empty((len(gains), len(den) - 1), dtype=complex)
    for i, k in enumerate(gains):
        roots = np.roots(np.polyadd(den, k * num))
        roots = np.concatenate([roots, np.full(len(den) - 1 - len(roots), np.nan)])
        if i:
            cost = np.nan_to_num(np.abs(out[i - 1][:, None] - roots[None, :]), nan=1e300)
            _, order = optimize.linear_sum_assignment(cost)
            roots = roots[order]
        out[i] = roots
    return gains, out


@takes(loop="system")
def breakaway(loop):
    """Points where branches meet, as (s, gain): the real roots of N' D - N D' = 0 with a positive gain."""
    num, den = loop.polynomials()
    roots = np.roots(np.polysub(np.polymul(np.polyder(num), den), np.polymul(num, np.polyder(den))))
    found = []
    for r in roots:
        n = np.polyval(num, r)
        if n != 0:
            k = -np.polyval(den, r) / n
            if abs(k.imag) < 1e-7 * max(1.0, abs(k)) and k.real > 0:
                found.append((complex(r), float(k.real)))
    return sorted(found, key=lambda v: v[1])


def _time_axis(g, stop, points):
    if stop is None:
        p = g.poles()
        rate = -np.log(np.maximum(np.abs(p), 1e-300)) / g.dt if g.dt else -p.real
        size = np.abs(np.log(p[np.abs(p) > 0]) / g.dt if g.dt else p)
        slow = rate[rate > 1e-9 * max(size.max(initial=0), 1e-300)]
        stop = 8 / slow.min() if slow.size and (rate > -1e-9).all() else 10 / size[size > 0].min(initial=1.0) if size.size and size.any() else 1.0
        stop += g.delay
    points = whole(points)
    if points is None or points < 2:
        fault("The number of points must be a whole number from 2 on", "RESPONSE_LENGTH")
    stop = number(stop)
    if stop is None or stop < 0:
        fault("The end of the response must be a time from 0 on", "RESPONSE_LENGTH")
    count = math.floor(stop / g.dt + 1e-9) + 1 if g.dt else points
    if count > MAX_SAMPLES or count * g.outputs * g.inputs > MAX_VALUES:
        fault(f"The response would have {count} instants; at most {min(MAX_SAMPLES, MAX_VALUES // max(g.outputs * g.inputs, 1))} are computed. Choose an earlier end.", "RESPONSE_LENGTH")
    return np.arange(count) * g.dt if g.dt else np.linspace(0, stop, points)


def _held_response(g, t, x0, b, d):
    """x' = A x + B on a uniform grid, exact at every point."""
    if g.dt:
        x, y = x0.copy(), []
        for _ in t:
            tick(g.order)
            y.append(g.c @ x + d)
            x = g.a @ x + b
        y = np.array(y)
        k = round(g.delay / g.dt)
        return np.concatenate([np.zeros((min(k, len(t)), *y.shape[1:])), y[: max(len(t) - k, 0)]])
    n = g.order
    h = t[1] - t[0]
    e = linalg.expm(np.block([[g.a, b], [np.zeros((b.shape[1], n + b.shape[1]))]]) * h)
    phi, gam = e[:n, :n], e[:n, n:]
    x, y = x0.copy(), []
    for _ in t:
        tick(g.order)
        y.append(g.c @ x + d)
        x = phi @ x + gam
    return np.array(y)


@takes(g="system")
def step(g, stop=None, points=1001):
    """Times and response to a unit step: one array, or [k, output, input]."""
    t = _time_axis(g, stop, points)
    y = _held_response(g, t, np.zeros((g.order, g.inputs)), g.b, g.d)
    if g.delay and not g.dt:
        base = LTI(g.a, g.b, g.c, g.d)
        y = np.array([np.zeros_like(g.d) if v < g.delay else _exact_step(base, v - g.delay) for v in t])
    return t, y[:, 0, 0] if g.siso else y


def _exact_step(g, t):
    n, m = g.order, g.inputs
    tick(g.order)
    e = linalg.expm(np.block([[g.a, g.b], [np.zeros((m, n + m))]]) * t)
    return g.c @ e[:n, n:] + g.d


@takes(g="system")
def impulse(g, stop=None, points=1001):
    """Response to an impulse of area 1. A direct path would add an impulse to the output, which no plot can show: refused."""
    if g.dt:
        t = _time_axis(g, stop, points)
        x, y, late = g.b.copy(), [g.d], round(g.delay / g.dt)
        for _ in t[1:]:
            tick(g.order)
            y.append(g.c @ x)
            x = g.a @ x
        y = np.array(y)
        y = np.concatenate([np.zeros((min(late, len(t)), *y.shape[1:])), y[: max(len(t) - late, 0)]])
        return t, y[:, 0, 0] if g.siso else y
    if g.d.any():
        fault("The direct path D passes the impulse itself to the output")
    if g.delay:
        fault("Read the impulse response without the dead time and move it", "DEAD_TIME")
    t = _time_axis(g, stop, points)
    y = _held_response(g, t, g.b.astype(float), np.zeros_like(g.b), g.d)
    return t, y[:, 0, 0] if g.siso else y
