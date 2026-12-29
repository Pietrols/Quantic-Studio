"""Load exponents and the Jacobian with voltage-dependent demand."""
import numpy as np
import pytest
from qe_power.adapters.pandapower.public_cases import load_reference
from qe_power.native.core import build_ybus, prepare
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.loads import Demand
from qe_power.native.loadflow.mismatch import jacobian
from qe_power.native.loadflow.options import Options


def mixed_case14():
    """case14 with four load models. The exponential one uses hypothetical exponents."""
    model = load_reference("case14").model
    kinds = ["constant_current", "constant_impedance", "zip", "exponential"]
    for k, row in enumerate(model["loads"]):
        row["model"] = kinds[k % 4]
        if row["model"] == "zip":
            row.update(p_zip=[0.2, 0.3, 0.5], q_zip=[0.5, 0.5, 0])
        elif row["model"] == "exponential":
            row.update(p_exponent=1.3, q_exponent=3.1)
    return prepare(model).value


def test_exponential_load_draws_its_formula():
    snapshot = mixed_case14()
    result = solve_nr(snapshot, Options(1e-9, 30))
    assert result.valid
    node, p0, a, q0, b = next(t for t in snapshot.load_terms if t[2] == 1.3)
    drawn = -(result.voltage * np.conj(build_ybus(snapshot) @ result.voltage))[node] * 100
    v = abs(result.voltage[node])
    assert snapshot.kinds[node] == "pq"
    assert drawn.real == pytest.approx(100 * p0 * v ** a, abs=1e-7)
    assert drawn.imag == pytest.approx(100 * q0 * v ** b, abs=1e-7)


def test_ignoring_voltage_dependency_gives_the_constant_power_solution():
    plain = solve_nr(prepare(load_reference("case14").model).value, Options(1e-9, 30))
    fixed = solve_nr(mixed_case14(), Options(1e-9, 30, load_voltage_dependency=False))
    np.testing.assert_allclose(fixed.voltage, plain.voltage, atol=1e-10, rtol=0)


def test_jacobian_matches_finite_differences_at_a_non_flat_state():
    """Every entry on case14, including load slopes and a magnitude variable moved by remote control."""
    snapshot = mixed_case14()
    Y, demand = build_ybus(snapshot), Demand(snapshot)
    rng = np.random.default_rng(14)
    size = len(snapshot.node_ids)
    p_nodes = np.array([i for i in range(size) if snapshot.kinds[i] != "slack"])
    q_nodes = np.array([i for i in range(size) if snapshot.kinds[i] == "pq"])
    regulator = next(i for i in range(size) if snapshot.kinds[i] == "pv")
    magnitude_vars = np.array([regulator, *q_nodes[1:]])
    angles, magnitudes = rng.uniform(-0.3, 0.3, size), rng.uniform(0.9, 1.1, size)

    def excess(x):
        a, m = angles.copy(), magnitudes.copy()
        a[p_nodes] += x[:len(p_nodes)]
        m[magnitude_vars] += x[len(p_nodes):]
        V = m * np.exp(1j * a)
        S, (p, q) = V * np.conj(Y @ V), demand.specified(m)
        return np.r_[(S.real - p)[p_nodes], (S.imag - q)[q_nodes]]

    n, h = len(p_nodes) + len(magnitude_vars), 1e-6
    numerical = np.column_stack([(excess(h * e) - excess(-h * e)) / (2 * h) for e in np.eye(n)])
    V = magnitudes * np.exp(1j * angles)
    analytic = jacobian(Y, V, p_nodes, q_nodes, p_nodes, magnitude_vars, demand.slopes(magnitudes)).toarray()
    np.testing.assert_allclose(analytic, numerical, rtol=1e-6, atol=1e-7)
