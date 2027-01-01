"""A second calculation of every voltage and current at the relays, phase by phase (WP-3.65).

The engine works with sequences and one formula per fault type. Here the network is one system of 3 x 3 blocks for the phases a, b, c, and the
fault is a conductance between phases and earth. Both share nothing but the input data.
"""
import cmath
import copy
import math
import random

import numpy as np
from qe_power.native.fault import PHASES
from qe_power.native.protection.anywhere import FaultPlace
from test_relay_operation import KINDS, command, fault, radial

A = cmath.exp(2j * math.pi / 3)
TO_PHASES = np.array([[1, 1, 1], [1, A ** 2, A], [1, A, A ** 2]])
SOLID = 1e9  # siemens


def phases(z0, z1, z2):
    return TO_PHASES @ np.diag([z0, z1, z2]) @ np.linalg.inv(TO_PHASES)


def block(node):
    return slice(3 * node, 3 * node + 3)


def network_of(draw):
    lines = draw.randint(1, 4)
    names = "abcdef"[:lines + 1]
    network = radial(lines, tuple(draw.sample(names, draw.randint(1, 2))), lines > 1 and draw.random() < 0.4)
    for n in range(draw.randint(0, 2)):
        start, end = draw.sample(names, 2)
        network["lines"].append(copy.deepcopy(network["lines"][0]) | {"id": f"x{n}", "name": f"x{n}", "from": {"terminal": start}, "to": {"terminal": end}})
    for line in network["lines"]:
        line |= {"length_km": draw.uniform(0.3, 8), "x0_ohm_per_km": draw.uniform(0.3, 1.5), "r0_ohm_per_km": draw.uniform(0.1, 0.6)}
    for grid in network["external_grids"]:
        grid |= {"s_sc_max_mva": 10 ** draw.uniform(1, 3.3), "x0x1_max": draw.uniform(0.4, 5), "x2x1_max": draw.uniform(0.6, 1.4), "r0x0_max": draw.uniform(0, 0.5), "rx_max": draw.uniform(0.02, 0.5)}
    return network, {name: n for n, name in enumerate(names)}


def solve_phases(network, index, line, share, kind, ohm, opened):
    """({(line, side): current into the line in kA}, {terminal: voltage in kV})."""
    index = index | {"F": len(index)}
    parts = []
    for row in network["lines"]:
        z1, z0 = (complex(row[f"r{n}_ohm_per_km"], row[f"x{n}_ohm_per_km"]) * row["length_km"] for n in ("", "0"))
        ends = [index.setdefault((row["id"], side), len(index)) if (row["id"], side) in opened else index[row[side]["terminal"]] for side in ("from", "to")]
        if row["id"] == line:
            parts += [(row["id"], "from", ends[0], index["F"], phases(z0 * share, z1 * share, z1 * share)), (row["id"], "to", ends[1], index["F"], phases(*(z * (1 - share) for z in (z0, z1, z1))))]
        else:
            parts.append((row["id"], None, *ends, phases(z0, z1, z1)))
    size = 3 * len(index)
    y, j = np.eye(size, dtype=complex) * 1e-12, np.zeros(size, dtype=complex)  # parts without supply stay solvable
    for _, _, p, q, z in parts:
        branch = np.linalg.inv(z)
        for m, n, sign in ((p, p, 1), (q, q, 1), (p, q, -1), (q, p, -1)):
            y[block(m), block(n)] += sign * branch
    for grid in network["external_grids"]:
        x1 = 11 ** 2 / grid["s_sc_max_mva"] / math.hypot(1, grid["rx_max"])
        z1, z0, at = complex(x1 * grid["rx_max"], x1), complex(grid["x0x1_max"] * x1 * grid["r0x0_max"], grid["x0x1_max"] * x1), block(index[grid["bus"]["terminal"]])
        source = np.linalg.inv(phases(z0, z1, z1 * grid["x2x1_max"]))
        y[at, at] += source
        j[at] += source @ (11 / math.sqrt(3) * np.array([1, A ** 2, A]))
    a, b, c = (3 * index["F"] + n for n in range(3))
    through = 1 / ohm if ohm else SOLID

    def join(p, q, siemens):
        for m, n, sign in ((p, p, 1), (q, q, 1), (p, q, -1), (q, p, -1)):
            y[m, n] += sign * siemens

    if kind == "three_phase":
        for n in (a, b, c):
            y[n, n] += through
    elif kind == "phase_to_earth":
        y[a, a] += through
    elif kind == "phase_to_phase":
        join(b, c, through)
    else:
        join(b, c, SOLID)
        y[b, b] += through
    v, currents = np.linalg.solve(y, j), {}
    for name, side, p, q, z in parts:
        current = np.linalg.inv(z) @ (v[block(p)] - v[block(q)])
        currents |= {(name, side): current} if side else {(name, "from"): current, (name, "to"): -current}
    return currents, {name: v[block(n)] for name, n in index.items() if name in network_names(network)}


def network_names(network):
    return {t["id"] for t in network["terminals"]}


def test_voltages_and_currents_in_100_random_networks():
    compared = 0
    for seed in range(100):
        draw = random.Random(seed)
        network, index = network_of(draw)
        line, share, kind, ohm = draw.choice(network["lines"])["id"], draw.uniform(0.01, 0.99), draw.choice(KINDS), draw.choice([0, 0, draw.uniform(0, 3)])
        opened = frozenset((row["id"], side) for row in network["lines"] for side in ("from", "to") if draw.random() < 0.12)
        asked = fault(line, 100 * share, kind, ohm)
        place = FaultPlace(network, command([], [asked]), asked, None)
        total, through, _ = place.at(opened)
        currents, voltages = solve_phases(network, index, line, share, kind, ohm, opened)
        for row in network["lines"]:
            for side in ("from", "to"):
                end = row["id"], side
                assert np.abs(PHASES @ through.get(end, np.zeros(3)) - currents[end]).max() < 1e-5 * max(total, 1e-3), (seed, end)
                at = place.voltage_at(*end, opened)
                if at is not None and end not in opened:
                    assert np.abs(PHASES @ at[0] - voltages[row[side]["terminal"]]).max() < 1e-5 * 11, (seed, end)
                    compared += 1
    assert compared > 300
