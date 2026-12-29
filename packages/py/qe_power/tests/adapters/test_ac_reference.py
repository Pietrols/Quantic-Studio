"""Independent public-case AC solver checks using pandapower's pi-equivalent inputs."""
import numpy as np
import pandapower as pp
import pytest
from pandapower import networks
from pandapower.pypower.idx_brch import (
    BR_B,
    BR_R,
    BR_X,
    F_BUS,
    PF,
    PT,
    QF,
    QT,
    SHIFT,
    T_BUS,
    TAP,
)
from pandapower.pypower.idx_bus import (
    BASE_KV,
    BS,
    BUS_TYPE,
    GS,
    PD,
    PV,
    QD,
    REF,
    VA,
    VM,
)
from pandapower.pypower.idx_gen import GEN_BUS, GEN_STATUS, PG, VG
from qe_power.native.core import build_ybus
from qe_power.native.core.network import Branch, Snapshot
from qe_power.native.loadflow import solve_nr
from qe_power.native.loadflow.fast_decoupled import solve_fd
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.options import Options


def branch(k, row):
    z = complex(row[BR_R], row[BR_X])
    y = 1 / z
    diag = y + 0.5j * row[BR_B]
    ratio = row[TAP] or 1
    phase = np.deg2rad(row[SHIFT])
    tap = ratio * np.exp(1j * phase)
    stamp = (diag / ratio**2, -y / tap.conjugate(), -y / tap, diag)
    return Branch(str(k), int(row[F_BUS]), int(row[T_BUS]), stamp,
                  1 / (ratio * z.imag), phase, z, row[BR_B], ratio)


@pytest.fixture(scope="module", params=["case9", "case14", "case30", "case57", "case118"])
def reference(request):
    net = getattr(networks, request.param)()
    pp.runpp(net, trafo_model="pi", calculate_voltage_angles=True, tolerance_mva=1e-10, numba=False)
    assert net.converged
    data = net._ppc
    bus, gen, lines = (data[k].real for k in ("bus", "gen", "branch"))
    base = data["baseMVA"]
    n = len(bus)
    nodes = tuple(map(str, range(n)))
    kinds = tuple({REF:"slack", PV:"pv"}.get(kind, "pq") for kind in bus[:, BUS_TYPE])
    vm = np.ones(n)
    p = -bus[:, PD].copy()
    for row in gen:
        if row[GEN_STATUS]:
            i = int(row[GEN_BUS])
            vm[i] = row[VG]
            if kinds[i] != "slack":
                p[i] += row[PG]
    assert len(net.ext_grid) == 1
    flat_angle = np.full(n, np.deg2rad(net.ext_grid.va_degree.iloc[0]))
    snapshot = Snapshot(
        base, nodes, dict(zip(nodes, range(n), strict=True)), bus[:, BASE_KV],
        tuple(branch(k, r) for k, r in enumerate(lines)),
        tuple((i, complex(r[GS], r[BS]) / base) for i, r in enumerate(bus)),
        p / base, -bus[:, QD] / base, vm, flat_angle, kinds,
    )
    return snapshot, bus, lines, data["internal"]["Ybus"]


def test_admittance(reference):
    snapshot, _, _, y = reference
    np.testing.assert_allclose(build_ybus(snapshot).toarray(), y.toarray(), atol=1e-12, rtol=0)


@pytest.mark.parametrize("method", ["NR", "XB", "BX", "GS"])
def test_ac_reference(reference, method):
    snapshot, bus, lines, _ = reference
    options = Options(1e-8, 10000 if method == "GS" else 100)
    if method == "NR":
        result = solve_nr(snapshot, options)
    elif method == "GS":
        result = solve_gs(snapshot, options, 1.5)
    else:
        result = solve_fd(snapshot, options, method, 0.5, 0.25)
    assert result.valid, (result.diagnostics, result.trace[-1:])
    assert result.iterations == result.trace[-1]["iteration"]
    np.testing.assert_allclose(abs(result.voltage), bus[:, VM], atol=1e-8, rtol=0)
    np.testing.assert_allclose(np.angle(result.voltage, deg=True), bus[:, VA], atol=1e-6, rtol=0)
    for name, col in (("from_mw", PF), ("from_mvar", QF), ("to_mw", PT), ("to_mvar", QT)):
        actual = [result.flows[str(i)][name] for i in range(len(lines))]
        np.testing.assert_allclose(actual, lines[:, col], atol=1e-6, rtol=0)
