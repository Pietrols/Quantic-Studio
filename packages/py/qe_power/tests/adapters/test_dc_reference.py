"""WP-3.17: public cases shipped by pandapower, loaded only in reference tests."""
import numpy as np
import pandapower as pp
import pytest
from pandapower import networks
from pandapower.pypower.idx_brch import BR_STATUS, BR_X, F_BUS, PF, SHIFT, T_BUS, TAP
from pandapower.pypower.idx_bus import BASE_KV, BUS_TYPE, GS, PD, REF, VA
from pandapower.pypower.idx_gen import GEN_BUS, GEN_STATUS, PG
from qe_power.native.core.network import Branch, Snapshot
from qe_power.native.loadflow import solve_dc


@pytest.mark.parametrize("case", ["case9", "case14", "case30", "case57", "case118"])
def test_public_dc_reference(case):
    net = getattr(networks, case)()
    pp.rundcpp(net, trafo_model="pi")
    assert net.converged
    data = net._ppc
    bus, gen, lines = (data[k].real for k in ("bus", "gen", "branch"))
    base = data["baseMVA"]
    n = len(bus)
    slack = bus[:, BUS_TYPE] == REF
    assert slack.sum() == 1
    # Only the reference angle is prescribed. Never feed solved flows or slack P back.
    p = -bus[:, PD].copy()
    for row in gen:
        i = int(row[GEN_BUS])
        if row[GEN_STATUS] and not slack[i]:
            p[i] += row[PG]
    assert np.all(lines[:, BR_STATUS])
    branches = tuple(
        Branch(str(k), int(r[F_BUS]), int(r[T_BUS]), (0j,) * 4,
               1 / (r[BR_X] * (r[TAP] or 1)), np.deg2rad(r[SHIFT]))
        for k, r in enumerate(lines)
    )
    nodes = tuple(map(str, range(n)))
    snapshot = Snapshot(
        base, nodes, dict(zip(nodes, range(n), strict=True)), bus[:, BASE_KV], branches,
        tuple((i, complex(g / base)) for i, g in enumerate(bus[:, GS]) if g),
        p / base, np.zeros(n), np.ones(n), np.where(slack, np.deg2rad(bus[:, VA]), 0),
        tuple("slack" if s else "pq" for s in slack),
    )
    result = solve_dc(snapshot)
    assert result.status == "solved", result.diagnostics
    np.testing.assert_allclose(np.rad2deg(list(result.angles_rad.values())), bus[:, VA], atol=1e-10, rtol=0)
    np.testing.assert_allclose(list(result.flows_mw.values()), lines[:, PF], atol=1e-10, rtol=0)
