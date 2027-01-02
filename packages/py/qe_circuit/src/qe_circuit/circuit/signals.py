"""The signal side of a mixed model as one device of the circuit (WP-6.29).

The states of the signals and every line between the two sides are unknowns of the same equations. So a controller sees the voltage of
this step and not that of the last one, and a loop through both sides needs no invented delay.
"""
from __future__ import annotations

import numpy as np

from qe_circuit.engine import Engine


class Signals:
    """The whole signal side as one device: its pins are the states x, the readings y and the lines u to the parts.

        dx/dt = f(t, x, y)        u = g(t, x, y)

    The slopes of f and g are measured by small changes and kept while the search converges well.
    """
    stores, steep, settled = True, False, None
    REFRESH = (2, 5, 9, 14, 20, 30)

    def __init__(self, ir, system):
        self.engine = Engine(ir, system.blocks)
        self.system, self.path = system, "signals"
        first = system.unknowns.index(next((u for u in system.unknowns if u[0] == "x"), None)) if self.engine.size else 0
        n = self.engine.size
        inputs, outputs = [], []
        self.lines = []
        items = {item["path"]: item for item in ir["parts"]}
        for part in system.parts:
            item = items[part.path]
            index = system.index[part.path]
            inputs += [index[k] for k in part.inputs]
            outputs += [index[k] for k in part.outputs]
            self.lines += item["inputs"]
        self.n, self.y = n, len(outputs)
        self.rows = [*range(first, first + n), *outputs, *inputs]
        self.x_rows = np.arange(first, first + n)
        self.y_rows, self.u_rows = np.array(outputs, dtype=int), np.array(inputs, dtype=int)
        self.state = self.engine.initial(0.0)
        self.slopes, self.for_modes = None, None
        self.values = None

    def evaluate(self, x, y):
        """(f, u) at the time of the system."""
        e, s = self.engine, self.state
        e.reading = y
        t = self.system.time
        signals = e.signals(s, t, x)
        out = []
        for der, xs, xe, index, ins in e.slopes:
            if e.guarded and not e.runs(e.blocks[index], s.d):
                out += [0.0] * (xe - xs)
            else:
                out += der(t, x[xs:xe].tolist(), s.d[index], [signals[i] for i in ins])
        self.values = signals
        return np.array(out + [signals[i] for i in self.lines], dtype=float)

    def load(self, v, old, gmin):
        n, m = self.n, self.n + self.y
        v = np.asarray(v, dtype=float)
        x, y = v[:n], v[n:m].tolist()
        turn = 0 if old is None else old + 1
        now = self.evaluate(x, y)
        modes = (self.state.d, self.system.mode)
        if self.slopes is None or turn in self.REFRESH or self.for_modes != id(self.state.d):
            jac = np.zeros((len(now), m))
            for k in range(m):
                step = 1e-7 * max(1.0, abs(v[k]))
                moved = v[:m].copy()
                moved[k] += step
                jac[:, k] = (self.evaluate(moved[:n], moved[n:].tolist()) - now) / step
            self.evaluate(x, y)
            self.slopes, self.for_modes = jac, id(modes[0])
        size = len(self.rows)
        i, g = np.zeros(size), np.zeros((size, size))
        i[:n] = -now[:n]
        i[m:] = v[m:] - now[n:]
        g[:n, :m], g[m:, :m] = -self.slopes[:n], -self.slopes[n:]
        g[m:, m:] = np.eye(size - m)
        q, c = np.zeros(size), np.zeros((size, size))
        q[:n] = x
        c[:n, :n] = np.eye(n)
        return i.tolist(), g.ravel().tolist(), q.tolist(), c.ravel().tolist(), turn, False

    def look(self, z):
        """All signals for the unknowns z, at the time of the system."""
        e = self.engine
        e.reading = z[self.y_rows].tolist()
        return e.signals(self.state, self.system.time, z[self.x_rows])
