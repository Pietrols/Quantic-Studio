"""Rules and algorithms that propose a controller (WP-6.19). A proposal is a set of values with its working, and is stored nowhere.

PID form throughout: u = K (e + 1/Ti * integral of e + Td * de/dt). Table and page of each rule are with the rule.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy import linalg, optimize, signal

from qe_circuit.base import show

from .analysis import frequency_response, margins, step
from .linear import LTI, fault, fitting, square, ss, takes, tf

ASTROM = "Astrom and Hagglund, PID Controllers, 2nd ed (1995)"
SEBORG = "Seborg et al., Process Dynamics and Control, 4th ed (2017)"


@dataclass
class Proposal:
    method: str
    values: dict
    source: str
    working: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def __getitem__(self, key):
        return self.values[key]

    def row(self, equation, substituted, result):
        self.working.append({"title": self.method, "equation": equation, "substituted": substituted, "result": result, "source": self.source})


# ---- what a rule needs to know about the process ----------------------------------------------------------------------------------


@takes(process="system")
def ultimate(process):
    """Gain at which the loop with a proportional controller just swings, and the period of that swing."""
    m = [g for g in margins(process)["gain_margins"] if g["margin"] > 0]
    if not m:
        fault("The loop has no gain at which it just swings, so rules that need the ultimate gain do not apply", "NO_ULTIMATE_GAIN")
    first = min(m, key=lambda g: g["margin"])
    return first["margin"], 2 * math.pi / first["frequency"]


@takes(process="system", t="reals", y="reals", size="number")
def reaction_curve(process=None, *, t=None, y=None, size=1.0):
    """Features of a step response: gain, steepest slope, and the tangent there with its apparent dead time L and height a.

    `process` is a system, or give measured times and values with the size of the step. Definitions of a and L: Astrom and Hagglund,
    figure 4.6, p. 135. First order with dead time from the times at 28.3 and 63.2 percent: these two values follow from the model
    itself, 1 - exp(-1/3) and 1 - exp(-1).
    """
    if process is not None:
        t, y = step(process, points=8001)
    if t is None or y is None or t.shape != y.shape or t.ndim != 1 or len(t) < 3 or np.diff(t).min() <= 0 or not size:
        fault("Measured values need times that rise, one value for each, at least three of them, and a size of the step that is not 0", "ARGUMENT")
    y = y / size
    y = y - y[0]
    slope = np.gradient(y, t)
    sign = 1.0 if abs(slope.max()) >= abs(slope.min()) else -1.0
    k = int(np.argmax(sign * slope))
    r = slope[k]
    if r == 0:
        fault("The response does not move", "NO_RESPONSE")
    dead = t[k] - y[k] / r
    out = {"slope": float(r), "L": float(dead), "a": float(r * dead)}
    final = float(process.dc_gain()) if process is not None else float(y[-1])
    if math.isfinite(final) and final != 0:
        z = y / final
        first, second = (float(np.interp(level, *_rising_part(z, t))) for level in (1 - math.exp(-1 / 3), 1 - math.exp(-1)))
        tau = 1.5 * (second - first)
        out |= {"gain": final, "tau": tau, "theta": max(second - tau, 0.0)}
    return out


def _rising_part(z, t):
    top = int(np.argmax(z >= 1)) or len(z) - 1
    z, t = np.maximum.accumulate(z[: top + 1]), t[: top + 1]
    keep = np.concatenate([[True], np.diff(z) > 0])
    return z[keep], t[keep]


# ---- PID rules ---------------------------------------------------------------------------------------------------------------------


def _pid(method, source, k, ti, td, rows, notes=()):
    p = Proposal(method, {"K": k, "Ti": ti, "Td": td}, source, notes=list(notes))
    for row in rows:
        p.row(*row)
    return p


@takes(a="number", dead="number", kind="text")
def ziegler_nichols_step(a, dead, kind="PID"):
    """Table 4.1, p. 136: P 1/a; PI 0.9/a, 3L; PID 1.2/a, 2L, L/2."""
    if a <= 0 or dead <= 0:
        fault("The rule needs a step response with an apparent dead time greater than 0")
    c, i, d = {"P": (1.0, math.inf, 0.0), "PI": (0.9, 3.0, 0.0), "PID": (1.2, 2.0, 0.5)}[_kind(kind)]
    return _pid(f"Ziegler-Nichols step response, {kind}", f"{ASTROM}, table 4.1, p. 136", c / a, i * dead, d * dead,
                [(f"K = {c} / a", f"a = {show(a)}", f"K = {show(c / a)}"), (f"Ti = {i} L, Td = {d} L", f"L = {show(dead)}", f"Ti = {show(i * dead)}, Td = {show(d * dead)}")],
                ["Aims at a decay of one quarter per swing, which overshoots much: a start for fine tuning."])


@takes(ku="number", tu="number", kind="text")
def ziegler_nichols_frequency(ku, tu, kind="PID"):
    """Table 4.2, p. 137: P 0.5 Ku; PI 0.4 Ku, 0.8 Tu; PID 0.6 Ku, 0.5 Tu, 0.125 Tu."""
    c, i, d = {"P": (0.5, math.inf, 0.0), "PI": (0.4, 0.8, 0.0), "PID": (0.6, 0.5, 0.125)}[_kind(kind)]
    return _pid(f"Ziegler-Nichols frequency response, {kind}", f"{ASTROM}, table 4.2, p. 137", c * ku, i * tu, d * tu,
                [(f"K = {c} Ku", f"Ku = {show(ku)}", f"K = {show(c * ku)}"), (f"Ti = {i} Tu, Td = {d} Tu", f"Tu = {show(tu)}", f"Ti = {show(i * tu)}, Td = {show(d * tu)}")],
                ["Aims at a decay of one quarter per swing, which overshoots much: a start for fine tuning.", "Other books print slightly different factors for PI."])


@takes(gain="number", tau="number", theta="number", closed_loop="number", kind="text")
def lambda_tuning(gain, tau, theta, closed_loop=None, kind="PI"):
    """Internal model control for K exp(-theta s) / (tau s + 1), table 12.1, with tau_c = theta when no wish is given (table 12.3, p. 210)."""
    c = theta if closed_loop is None else closed_loop
    if c + theta <= 0:
        fault("A process without dead time needs a wanted time constant of the closed loop")
    if _kind(kind) == "PI":
        k, ti, td = tau / (gain * (c + theta)), tau, 0.0
        row = ("K = tau / (Kp (tau_c + theta)), Ti = tau", k)
    else:
        k, ti, td = (tau + theta / 2) / (gain * (c + theta / 2)), tau + theta / 2, tau * theta / (2 * tau + theta)
        row = ("K = (tau + theta/2) / (Kp (tau_c + theta/2)), Ti = tau + theta/2, Td = tau theta / (2 tau + theta)", k)
    return _pid(f"Lambda (IMC), {kind}", f"{SEBORG}, section 12.3.1, table 12.1", k, ti, td,
                [(row[0], f"Kp = {show(gain)}, tau = {show(tau)}, theta = {show(theta)}, tau_c = {show(c)}", f"K = {show(k)}, Ti = {show(ti)}, Td = {show(td)}")])


@takes(gain="number", tau="number", theta="number", closed_loop="number")
def simc(gain, tau, theta, closed_loop=None):
    """Like lambda tuning for PI, with Ti at most 4 (tau_c + theta), so that a slow process still rejects load disturbances."""
    c = theta if closed_loop is None else closed_loop
    if c + theta <= 0:
        fault("A process without dead time needs a wanted time constant of the closed loop")
    k, ti = tau / (gain * (c + theta)), min(tau, 4 * (c + theta))
    return _pid("SIMC, PI", f"{SEBORG}, section 12.3.1", k, ti, 0.0,
                [("K = tau / (Kp (tau_c + theta)), Ti = min(tau, 4 (tau_c + theta))", f"Kp = {show(gain)}, tau = {show(tau)}, theta = {show(theta)}, tau_c = {show(c)}", f"K = {show(k)}, Ti = {show(ti)}")])


@takes(gain="number", tau="number", theta="number", kind="text")
def amigo(gain, tau, theta, kind="PI"):
    """Tables 12.5 and 12.6, p. 212, for K exp(-theta s) / (tau s + 1). Needs theta > 0.

    The PID gain is divided by the process gain as the table says. The printed Example 12.8 leaves that division out.
    """
    if theta <= 0:
        fault("The AMIGO rules need a dead time greater than 0")
    if _kind(kind) == "PI":
        k = 0.15 / gain + (0.35 - theta * tau / (theta + tau) ** 2) * tau / (gain * theta)
        ti = 0.35 * theta + 13 * theta * tau ** 2 / (tau ** 2 + 12 * theta * tau + 7 * theta ** 2)
        td, row, table = 0.0, "K = 0.15/Kp + (0.35 - theta tau/(theta + tau)^2) tau/(Kp theta), Ti = 0.35 theta + 13 theta tau^2/(tau^2 + 12 theta tau + 7 theta^2)", "12.5"
    else:
        k = (0.2 + 0.45 * tau / theta) / gain
        ti = (0.4 * theta + 0.8 * tau) / (theta + 0.1 * tau) * theta
        td = 0.5 * theta * tau / (0.3 * theta + tau)
        row, table = "K = (0.2 + 0.45 tau/theta)/Kp, Ti = (0.4 theta + 0.8 tau)/(theta + 0.1 tau) theta, Td = 0.5 theta tau/(0.3 theta + tau)", "12.6"
    return _pid(f"AMIGO, {kind}", f"{SEBORG}, table {table}, p. 212", k, ti, td, [(row, f"Kp = {show(gain)}, tau = {show(tau)}, theta = {show(theta)}", f"K = {show(k)}, Ti = {show(ti)}, Td = {show(td)}")],
                ["Not for a process that swings by itself or first moves the wrong way."])


def _kind(kind):
    if kind not in ("P", "PI", "PID"):
        fault(f"Unknown controller {kind!r}; use P, PI or PID")
    return kind


@takes(k="number", ti="time", td="number", n="number")
def pid_system(k, ti=math.inf, td=0.0, n=10.0):
    """The controller as a linear system, with the derivative filtered at n / Td."""
    out = tf([k], [1.0])
    if ti < math.inf:
        out = out + tf([k / ti], [1.0, 0.0])
    if td > 0:
        out = out + tf([k * td, 0.0], [td / n, 1.0])
    return out


# ---- lead and lag --------------------------------------------------------------------------------------------------------------------


@takes(process="system", phase_margin="number", crossover="number")
def lead(process, phase_margin, crossover):
    """Lead compensator K (1 + s T a) / (1 + s T) with its greatest phase at the wanted crossover.

    The phase of the lead is at most asin((a - 1) / (a + 1)), reached at 1 / (T sqrt a), where its size is sqrt a.
    """
    g = complex(frequency_response(process, crossover)[0])
    need = phase_margin - 180 - math.degrees(np.angle(g))
    need = (need + 180) % 360 - 180
    if not 0 < need < 80:
        fault(f"The compensator would have to turn the phase by {need:.1f} degrees at this frequency; one lead gives 0 to about 65. Choose another crossover or a lag.", "NO_LEAD")
    s = math.sin(math.radians(need))
    a = (1 + s) / (1 - s)
    t = 1 / (crossover * math.sqrt(a))
    k = 1 / (abs(g) * math.sqrt(a))
    p = Proposal("Lead compensator", {"K": k, "a": a, "T": t, "system": tf([k * a * t, k], [t, 1.0])}, "From the frequency response of the process")
    p.row("phase needed = PM - 180 - arg G(jw)", f"PM = {show(phase_margin)}, w = {show(crossover)}, arg G = {show(math.degrees(np.angle(g)))} deg", f"{show(need)} deg")
    p.row("a = (1 + sin) / (1 - sin), T = 1 / (w sqrt a), K = 1 / (|G| sqrt a)", f"|G| = {show(abs(g))}", f"a = {show(a)}, T = {show(t)}, K = {show(k)}")
    return p


@takes(process="system", phase_margin="number", error_constant="number", reserve="number")
def lag(process, phase_margin, error_constant, reserve=6.0):
    """Lag compensator K (1 + s T) / (1 + s T b): the static gain rises to the wanted error constant, the crossover stays low.

    The zero is a decade below the crossover, which costs at most atan(1/10) = 5.7 degrees of phase; `reserve` covers it.
    """
    num, den = process.polynomials()
    zeros_at_origin = len(den) - len(np.trim_zeros(den, "b"))
    static = num[-1] / np.trim_zeros(den, "b")[-1]
    k = error_constant / static

    def excess(w):
        return math.degrees(np.unwrap(np.angle(frequency_response(process, np.geomspace(w / 1e4, w, 400))))[-1]) + 180 - phase_margin - reserve
    grid = np.geomspace(*_span(process), 2000)
    values = [excess(w) for w in grid]
    cross = [j for j in range(len(grid) - 1) if values[j] > 0 >= values[j + 1]]
    if not cross:
        fault("At no frequency does the process have the phase that this margin needs", "NO_LAG")
    w = optimize.brentq(excess, grid[cross[0]], grid[cross[0] + 1])
    size = abs(k * complex(frequency_response(process, w)[0]))
    if size <= 1:
        fault("The wanted error constant needs no lag: a plain gain is enough", "NO_LAG")
    t = 10 / w
    p = Proposal("Lag compensator", {"K": k, "b": size, "T": t, "system": tf([k * t, k], [size * t, 1.0])}, "From the frequency response of the process")
    p.row(f"K = wanted constant / limit of s^{zeros_at_origin} G(s)", f"{show(error_constant)} / {show(static)}", f"K = {show(k)}")
    p.row("crossover where the phase is PM + reserve - 180, b = |K G|, T = 10 / w", f"PM = {show(phase_margin)}, reserve = {show(reserve)}", f"w = {show(w)}, b = {show(size)}, T = {show(t)}")
    return p


def _span(g):
    s = np.abs(np.concatenate([g.poles(), g.zeros()]))
    s = s[s > 0]
    return (s.min() / 1000, s.max() * 1000) if s.size else (1e-3, 1e3)


# ---- state feedback -------------------------------------------------------------------------------------------------------------------


@takes(a="reals", b="reals")
def controllable_rank(a, b):
    """Rank by the staircase of reachable directions, which does not take powers of A."""
    from .linear import _reachable
    a = square(a)
    return len(_reachable(a, fitting(b, len(a), "B"), np.zeros((1, len(a))), 1e-9)[0])


@takes(a="reals", b="reals", poles="roots")
def place(a, b, poles):
    """K of u = -K x that puts the poles of A - B K where asked."""
    a = square(a)
    n = len(a)
    b = fitting(b, n, "B")
    p = np.asarray(poles, dtype=complex).ravel()
    if len(p) != n:
        fault(f"{n} poles are needed")
    if abs(np.poly(p).imag).max() > 1e-9 * abs(np.poly(p)).max():
        fault("Complex poles must come in pairs")
    if controllable_rank(a, b) < n:
        fault("The input does not reach every state, so not every pole can be moved", "NOT_CONTROLLABLE")
    if b.shape[1] == 1:
        # In the basis T = [t1 .. tn] of the companion form the gain is the difference of the coefficients.
        own, wanted = np.real(np.poly(a)), np.real(np.poly(p))
        t = np.empty((n, n))
        t[:, [n - 1]] = b
        for j in range(n - 1, 0, -1):
            t[:, [j - 1]] = a @ t[:, [j]] + own[n - j] * b
        k = np.linalg.solve(t.T, (wanted - own)[:0:-1]).reshape(1, n)
    else:
        if max(np.sum(np.abs(p - q) < 1e-9) for q in p) > b.shape[1]:
            fault("With several inputs a pole may repeat at most as often as there are inputs")
        k = signal.place_poles(a, b, p).gain_matrix
    out = Proposal("Pole placement", {"K": k, "poles": np.linalg.eigvals(a - b @ k)}, "det(s I - A + B K) = product of (s - p)")
    out.row("det(s I - A + B K) = wanted polynomial", f"A = {show(a)}, B = {show(b)}, poles = {[complex(np.round(v, 6)) for v in p]}", f"K = {show(k)}")
    return out


@takes(a="reals", b="reals", q="reals", r="reals", dt="number")
def lqr(a, b, q, r, dt=0.0):
    """K that makes the integral of x' Q x + u' R u least, from the Riccati equation."""
    a, q, r = square(a), np.atleast_2d(q), np.atleast_2d(r)
    b = fitting(b, len(a), "B")
    if q.shape != a.shape or r.shape != (b.shape[1], b.shape[1]):
        fault(f"Q must be {len(a)} x {len(a)} and R {b.shape[1]} x {b.shape[1]}; they are {q.shape[0]} x {q.shape[1]} and {r.shape[0]} x {r.shape[1]}")
    if not np.allclose(q, q.T) or np.linalg.eigvalsh(q).min() < -1e-10 * max(1, np.abs(q).max()):
        fault("Q must be symmetric without negative eigenvalues")
    if not np.allclose(r, r.T) or np.linalg.eigvalsh(r).min() <= 0:
        fault("R must be symmetric with positive eigenvalues")
    try:
        s = linalg.solve_discrete_are(a, b, q, r) if dt else linalg.solve_continuous_are(a, b, q, r)
    except (np.linalg.LinAlgError, ValueError) as exc:
        fault(f"The Riccati equation has no stabilising solution: an unstable state is out of reach of the input, or Q does not see it ({exc})", "NO_RICCATI")
    k = np.linalg.solve(r + b.T @ s @ b, b.T @ s @ a) if dt else np.linalg.solve(r, b.T @ s)
    rest = a.T @ s @ a - s - a.T @ s @ b @ k + q if dt else a.T @ s + s @ a - s @ b @ k + q
    p = Proposal("Linear quadratic regulator", {"K": k, "S": s, "poles": np.linalg.eigvals(a - b @ k)}, "Ogata, Modern Control Engineering, 4th ed (2002), section 12-8")
    p.row("A'S + S A - S B R^-1 B' S + Q = 0, K = R^-1 B' S" if not dt else "A'S A - S - A'S B K + Q = 0, K = (R + B'S B)^-1 B'S A", f"Q = {show(q)}, R = {show(r)}", f"K = {show(k)}, largest remainder {np.abs(rest).max():.2g}")
    return p


@takes(a="reals", c="reals", poles="roots")
def observer(a, c, poles):
    """L of xh' = A xh + B u + L (y - C xh): pole placement for the transposed system."""
    a = square(a)
    p = place(a.T, fitting(np.atleast_2d(c).T, len(a), "C"), poles)
    out = Proposal("Observer", {"L": p["K"].T, "poles": p["poles"]}, "det(s I - A + L C) = product of (s - p)")
    out.row("place(A', C', poles)'", p.working[0]["substituted"], f"L = {show(p['K'].T)}")
    return out


@takes(a="reals", c="reals", q="reals", r="reals", dt="number")
def kalman(a, c, q, r, dt=0.0):
    """Steady gain of the Kalman filter for process noise of density Q on the states and measurement noise R."""
    a = square(a)
    p = lqr(a.T, fitting(np.atleast_2d(c).T, len(a), "C"), q, r, dt)
    out = Proposal("Kalman filter", {"L": p["K"].T, "P": p["S"], "poles": p["poles"]}, "Dual of the linear quadratic regulator")
    out.row("lqr(A', C', Q, R)'", p.working[0]["substituted"], f"L = {show(p['K'].T)}" + (" (gain for the predicted state)" if dt else ""))
    return out


@takes(process="system", k="reals", gain="reals")
def output_feedback(process, k, gain):
    """The controller that estimates the states and feeds them back, as a system from y to u (without the minus sign of the loop)."""
    if not process.order:
        fault("The process has no states to estimate")
    k, gain = fitting(np.atleast_2d(k).T, process.order, "K").T, fitting(gain, process.order, "L")
    if (len(k), gain.shape[1]) != (process.inputs, process.outputs):
        fault("K needs one row for each input of the process and L one column for each output")
    return LTI(process.a - process.b @ k - gain @ process.c + gain @ process.d @ k, gain, k, np.zeros((k.shape[0], gain.shape[1])), process.dt)


__all__ = ["Proposal", "amigo", "kalman", "lag", "lambda_tuning", "lead", "lqr", "observer", "output_feedback", "pid_system", "place", "reaction_curve", "simc", "ss", "ultimate", "ziegler_nichols_frequency", "ziegler_nichols_step"]
