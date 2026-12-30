"""A fault reference in phase quantities: every conductor, winding and star point is a node.

No sequence network is used to connect anything. Transformers are three single-phase
units wired as their vector group says, so the delta path, the factor 3 of a neutral
impedance and the winding shifts all have to come out of Kirchhoff's laws. Volts, amperes
and ohms throughout; dense matrices, because these networks are tiny.
"""
import numpy as np

A = np.exp(2j * np.pi / 3)
F = np.array([[1, 1, 1], [1, A * A, A], [1, A, A * A]])
POSITIVE = np.array([1, A * A, A])


def matrix(z0, z1, z2):
    """Phase impedance matrix of a rotating machine or line given by its three test values."""
    return F @ np.diag([z0, z1, z2]) @ np.linalg.inv(F)


class PhaseModel:
    def __init__(self, voltage_pu=1.0):
        self.index, self.entries, self.sources, self.kv, self.v = {}, [], [], {}, voltage_pu

    def node(self, name):
        return self.index.setdefault(name, len(self.index))

    def bus(self, name, kv):
        self.kv[name] = kv
        return [self.node((name, p)) for p in range(3)]

    def three(self, name):
        return [self.node((name, p)) for p in range(3)]

    def between(self, ends, y):
        """Three coupled branches from ends[0] to ends[1]; an end None is earth."""
        for a, first in enumerate(ends):
            for b, second in enumerate(ends):
                if first is not None and second is not None:
                    for p in range(3):
                        for q in range(3):
                            self.entries.append((first[p], second[q], y[p, q] * (1 if a == b else -1)))

    def earth(self, node, ohm):
        """None leaves the star point free; zero is solid earthing."""
        if ohm is not None:
            self.entries.append((node, node, 1 / (ohm or 1e-9)))

    def line(self, a, b, z0, z1, b0=0.0):
        self.between((self.three(a), self.three(b)), np.linalg.inv(matrix(z0, z1, z1)))
        for name in (a, b):
            self.between((self.three(name), None), matrix(0.5j * b0, 0, 0))

    def machine(self, bus, z0, z1, z2, neutral, angle=0.0):
        """Star-connected voltage source behind its impedance, with a real star point."""
        n = self.node((f"{bus}-star-{len(self.index)}", 0))
        y = np.linalg.inv(matrix(z0, z1, z2))
        self.between((self.three(bus), [n] * 3), y)
        self.earth(n, neutral)
        force = self.v * self.kv[bus] * 1000 / np.sqrt(3) * POSITIVE * np.exp(1j * np.radians(angle))
        current = y @ force
        self.sources += [(node, i) for node, i in zip(self.three(bus), current, strict=True)] + [(n, -current.sum())]

    def bank(self, windings, mva):
        """Single-phase units. windings: (bus, kind, rated kV, leg in per unit, neutral ohm)."""
        core = [self.node((f"core-{len(self.index)}", p)) for p in range(3)]
        for bus, kind, kv, leg, neutral in windings:
            phase = self.three(bus)
            star = self.node((f"{bus}-neutral-{len(self.index)}", 0)) if kind in ("Y0", "Y6") else None
            if star is not None:
                self.earth(star, neutral)
            for p in range(3):
                # The end each winding starts and stops at. D11 and D1 are the two ways to close a delta.
                start, stop = {"Y0": (phase[p], star), "Y6": (star, phase[p]),
                               "D+": (phase[p], phase[(p + 1) % 3]), "D-": (phase[p], phase[(p + 2) % 3])}[kind]
                turns = kv * 1000 / (np.sqrt(3) if star is not None else 1)
                column = [(start, 1 / turns), (stop, -1 / turns), (core[p], -1)]
                self.entries += [(i, j, x * y * mva * 1e6 / 3 / leg) for i, x in column for j, y in column]

    def fault(self, bus, kind, zf=0j):
        """(phase currents at the fault in kA, phase-to-earth voltages per bus in per unit)."""
        size = len(self.index)
        y, current = np.zeros((size, size), dtype=complex), np.zeros(size, dtype=complex)
        for i, j, value in self.entries:
            y[i, j] += value
        for i, value in self.sources:
            current[i] += value
        y += np.eye(size) * 1e-11  # holds parts without any earth connection; far below every other path
        a, b, c = self.three(bus)
        rows = {"three_phase": [(a, 1), (b, 1), (c, 1)], "phase_to_earth": [(a, 1)], "two_phase_to_earth": [(b, 1), (c, 1)]}
        # Each fault condition is one extra equation with the fault current as its unknown.
        conditions = [([(b, 1), (c, -1)], zf)] if kind == "phase_to_phase" else None
        if kind == "two_phase_to_earth":
            conditions = [([(b, 1)], None), ([(c, 1)], None)]
        elif conditions is None:
            conditions = [([pair], zf) for pair in rows[kind]]
        m = len(conditions)
        full = np.zeros((size + m, size + m), dtype=complex)
        full[:size, :size] = y
        for k, (taps, z) in enumerate(conditions):
            for i, sign in taps:
                full[i, size + k] = sign
                full[size + k, i] = sign
            if z is None:  # b and c meet first; their joint current passes the fault impedance
                full[size + k, size:] = -zf
            else:
                full[size + k, size + k] = -z
        answer = np.linalg.solve(full, np.concatenate([current, np.zeros(m)]))
        out = np.zeros(3, dtype=complex)
        for k, (taps, _) in enumerate(conditions):
            for i, sign in taps:
                out[(a, b, c).index(i)] += sign * answer[size + k]
        volts = {name: np.abs(answer[self.three(name)]) / (kv * 1000 / np.sqrt(3)) for name, kv in self.kv.items()}
        return out / 1000, volts
