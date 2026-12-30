"""MATPOWER import: admittances and powers straight from the rows of the file, by the definitions of caseformat.m (WP-3.41)."""
import numpy as np
import pytest
from qe_power.adapters.pandapower.public_cases import case_file
from qe_power.io import import_network
from qe_power.native.core import build_ybus, compile_model
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options


def codes(outcome):
    return [d.code for d in outcome.diagnostics]


def imported(text, name="case.m"):
    outcome = import_network(name, text)
    assert outcome.value is not None, [d.message for d in outcome.diagnostics]
    return outcome


def from_rows(snapshot, bus, branch, base):
    """Admittance matrix of the rows, in the node order of the snapshot."""
    at = {int(r[0]): snapshot.terminal_to_node[f"bus-{int(r[0])}"] for r in bus if r[1] != 4}
    y = np.zeros((len(at), len(at)), dtype=complex)
    for r in bus:
        if r[1] != 4:
            y[at[int(r[0])], at[int(r[0])]] += complex(r[4], r[5]) / base
    for r in branch:
        if r[10] > 0:
            i, j = at[int(r[0])], at[int(r[1])]
            series, tap = 1 / complex(r[2], r[3]), (r[8] or 1) * np.exp(1j * np.radians(r[9]))
            y[i, i] += (series + 0.5j * r[4]) / abs(tap) ** 2
            y[j, j] += series + 0.5j * r[4]
            y[i, j] -= series / np.conj(tap)
            y[j, i] -= series / tap
    return y


@pytest.mark.parametrize("name", ["case9", "case14", "case30", "case57", "case118"])
def test_public_cases_keep_every_admittance_and_the_solution(name):
    text, bus, _, branch, base = case_file(name)
    outcome = imported(text)
    snapshot = compile_model(outcome.value).value
    np.testing.assert_allclose(build_ybus(snapshot).toarray(), from_rows(snapshot, bus, branch, base), rtol=1e-12, atol=1e-12)
    found = solve_nr(snapshot, Options(1e-8, 50))
    order = [snapshot.terminal_to_node[f"bus-{int(r[0])}"] for r in bus]
    np.testing.assert_allclose(np.abs(found.voltage[order]), bus[:, 7], atol=1e-9)
    report = next(d for d in outcome.diagnostics if d.code == "SOLUTION")
    assert report.message.startswith("The voltages in the file fit the imported network")


SMALL = """function mpc = small
mpc.version = '2';  % the string 'a % b' is no comment
mpc.baseMVA = 50;
mpc.bus = [
  1 3 0   0  0 0 1 1 0 110 1 1.1 0.9;
  2 1 40 10  1 5 1 1 0 20  1 1.1 0.9;   % a load, a shunt
  7, 1, -6, 2, 0, 0, 1, 1, 0, 20, 1, 1.1, 0.9
  8 4 5 1 0 0 1 1 0 20 1 1.1 0.9 ];
mpc.gen = [ 1 0 0 Inf -Inf 1.02 100 1 9999 0; 2 5 1 3 3 1 10 1 5 0 ];
mpc.branch = [
  1 2 0.01 0.1 0.04 60 0 0 0.95 -30 1 -360 360;
  2 1 0.01 0.1 0.04 60 0 0 1.05 0 1 -360 360;
  2 7 0.02 0.04 -0.02 0 0 0 0 0 1 ...
     -360 360;
  7 2 0 0 0 0 0 0 0 0 1 -360 360 ];
mpc.gencost = [ 2 0 0 2 10 0; 2 0 0 2 10 0 ];
"""


def test_a_branch_out_of_service_and_a_case_that_is_not_solved():
    text, bus, _, branch, base = case_file("case9")
    first = "\t".join(repr(float(v)) for v in branch[2][:13])
    branch[2][10] = 0
    assert first in text
    outcome = imported(text.replace(first, "\t".join(repr(float(v)) for v in branch[2][:13])))
    snapshot = compile_model(outcome.value).value
    np.testing.assert_allclose(build_ybus(snapshot).toarray(), from_rows(snapshot, bus, branch, base), rtol=1e-12, atol=1e-12)
    assert sum(r.get("out_of_service", False) for r in outcome.value["transformers_2w"]) == 1  # ratio 1, not 0: by the format a transformer
    # The voltages belong to the network with this line, so they cannot fit any more.
    assert "do not balance the power" in outcome.diagnostics[-1].message


def test_details_of_a_small_case():
    outcome = imported(SMALL, "small case.m")
    model, rows = outcome.value, {r["id"]: r for kind in outcome.value.values() if isinstance(kind, list) for r in kind}
    assert model["network_id"] == "small case" and model["base_mva"] == 50
    assert rows["bus-8"]["out_of_service"] is True
    assert rows["infeed-7"] | {"p_mw": 6, "q_mvar": -2} == rows["infeed-7"]  # negative load
    assert rows["shunt-2"]["p_mw"] == 1 and rows["shunt-2"]["q_mvar"] == -5  # 5 Mvar injected
    assert rows["generator-1-1"]["control"] == "slack" and "q_max_mvar" not in rows["generator-1-1"]
    assert rows["generator-2-1"]["control"] == "pq"
    assert (rows["transformer-1-2-1"]["hv"], rows["transformer-2-1-1"]["hv"]) == ({"terminal": "bus-1"}, {"terminal": "bus-1"})  # 110 kV is HV either way
    assert rows["line-7-2-1"]["kind"] == "coupler"
    assert "max_current_ka" not in rows["line-2-7-1"]
    assert sorted(set(codes(outcome))) == ["ASSUMED", "NOT_IMPORTED", "SIMPLIFIED", "SOLUTION"]
    snapshot = compile_model(model).value
    bus = [[1, 3, 0, 0, 0, 0], [2, 1, 0, 0, 1, 5]]
    seen = build_ybus(snapshot).toarray()
    a, b = snapshot.terminal_to_node["bus-1"], snapshot.terminal_to_node["bus-2"]
    first, second = 0.95 * np.exp(-1j * np.pi / 6), 1.05
    series, half = 1 / complex(0.01, 0.1), 0.02j
    assert seen[a, a] == pytest.approx((series + half) / abs(first) ** 2 + series + half)
    assert seen[a, b] == pytest.approx(-series / np.conj(first) - series / second)
    assert seen[b, a] == pytest.approx(-series / first - series / second)
    # Bus 7 joins bus 2 through the closed switch, so the line between them is a loop: only its charging remains.
    assert seen[b, b] == pytest.approx(series + half + (series + half) / second ** 2 + complex(*bus[1][4:]) / 50 - 0.02j)


@pytest.mark.parametrize("change,word", [
    (("mpc.baseMVA = 50;", ""), "no baseMVA"),
    (("];\nmpc.gencost", "];\nmpc.branch(:, 3) = mpc.branch(:, 3) / 2;\nmpc.gencost"), "line 16: the case calculates branch"),
    (("2 1 40 10", "2 1 40/2 10"), "line 6: bus holds something that is not a number"),
    (("2 1 0.01 0.1", "2 1 -0.01 0.1"), "negative resistance (transformer-2-1-1)"),
    (("2 7 0.02", "2 9 0.02"), "bus 9, which is not in the bus data"),
    (("  7, 1, -6", "  2, 1, -6"), "Bus 2 appears twice"),
    (("1 2 0.01 0.1 0.04 60 0 0 0.95 -30 1 -360 360", "1 2 0.01 0.1 0.04 60 0 0 0.95 -30 1 -360"), "different lengths"),
    (("mpc.gen = [", "mpc.other = ["), "no gen data"),
])
def test_what_cannot_be_read_is_refused_with_the_place(change, word):
    assert change[0] in SMALL
    outcome = import_network("small.m", SMALL.replace(*change, 1))
    assert outcome.value is None and codes(outcome) == ["IMPORT_FAILED"]
    assert word in outcome.diagnostics[0].message


def test_only_known_files_and_never_run_as_program(tmp_path):
    assert "only MATPOWER" in import_network("network.xlsx", "").diagnostics[0].message
    target = tmp_path / "hacked"
    text = SMALL + f"\nsystem('touch {target}');\n"
    assert import_network("small.m", text).value is not None and not target.exists()
