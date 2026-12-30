"""PSS/E raw data import, revision 33: every expected admittance is written out from the definition of the format (WP-3.41)."""
import numpy as np
import pytest
from qe_power.adapters.pandapower.public_cases import case_file
from qe_power.io import import_network
from qe_power.io.psse.records import fields_of
from qe_power.native.core import build_ybus, compile_model
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options

SECTIONS = ("bus", "load", "fixed", "gen", "branch", "transformer", "area", "dc", "vsc", "correction", "mtdc", "section", "zone", "transfer", "owner", "facts", "switched", "gne", "motor")


def raw(head="0, 100.0, 33, 0, 1, 50.0 / a comment", **rows):
    lines = [head, "first title", "second / title, with 'signs"]
    for name in SECTIONS:
        lines += [*rows.get(name, []), f"0 / END OF {name} DATA"]
    return "\n".join([*lines, "Q", ""])


BUSES = ["1,'NORTH, A/B  ', 110.0,3, 1, 1, 1,1.02,  0.0", "2,'MIDDLE', 20.0,1", "3 'SOUTH' 10.0 2 1 1 1 1.0 0.0"]
GEN = ["1,'1 ', 0, 0, 9999, -9999, 1.02, 0, 100, 0, 1, 0, 0, 1, 1", "3,'1 ', 5, 1, 8, -8, 1.0, 0, 20, 0, 0.2, 0, 0, 1, 1, 100, 15, 0"]


def imported(**rows):
    outcome = import_network("case.raw", raw(**({"bus": BUSES, "gen": GEN} | rows)))
    assert outcome.value is not None, [d.message for d in outcome.diagnostics]
    snapshot = compile_model(outcome.value)
    assert snapshot.value is not None, [d.message for d in snapshot.diagnostics]
    return outcome, snapshot.value, {r["id"]: r for kind in outcome.value.values() if isinstance(kind, list) for r in kind}


def seen(snapshot, *buses):
    """Admittance matrix at the given buses, inner nodes eliminated."""
    y = build_ybus(snapshot).toarray()
    keep = [snapshot.terminal_to_node[f"bus-{b}"] for b in buses]
    rest = [k for k in range(len(y)) if k not in snapshot.terminal_to_node.values()]
    if rest:
        y = y - y[:, rest] @ np.linalg.solve(y[np.ix_(rest, rest)], y[rest, :])
    return y[np.ix_(keep, keep)]


def two_ratios(z, t1, t2):
    """Ideal ratio t1 at bus I, z between, ideal ratio t2 at bus J."""
    return np.array([[1 / abs(t1) ** 2, -1 / (np.conj(t1) * t2)], [-1 / (t1 * np.conj(t2)), 1 / abs(t2) ** 2]]) / z


def transformer(code="1,1,1", data="0.01, 0.08, 50", first="1.05, 0, 0, 60", second="1.0, 0", magnetising="0, 0", status=1, i=1, j=2):
    return [f"{i},{j},0,'1 ',{code},{magnetising},2,'T1',{status},1,1.0", data, first, second]


RAD = np.pi / 180


@pytest.mark.parametrize("rows,z,t1,t2", [
    (transformer(), 0.01 + 0.08j, 1.05, 1.0),
    (transformer(first="1.05, 0, 30, 60", second="0.98, 0"), 0.01 + 0.08j, 1.05 * np.exp(30j * RAD), 0.98),
    (transformer(first="0.97, 0, -30, 60", second="1.03, 0", i=2, j=1), 0.01 + 0.08j, 0.97 * np.exp(-30j * RAD), 1.03),  # low side first
    (transformer(code="1,2,1"), (0.01 + 0.08j) * 100 / 50, 1.05, 1.0),  # per unit of 50 MVA
    (transformer(code="1,3,1", data="250000, 0.08, 50"), (0.005 + 1j * (0.08**2 - 0.005**2) ** 0.5) * 2, 1.05, 1.0),  # 250 kW of 50 MVA
    (transformer(code="2,1,1", first="115.5, 0, 0, 60", second="19.6, 0"), 0.01 + 0.08j, 115.5 / 110, 19.6 / 20),  # kV
    (transformer(code="3,1,1", first="1.05, 115, 0, 60", second="0.98, 21"), 0.01 + 0.08j, 1.05 * 115 / 110, 0.98 * 21 / 20),  # per unit of the nominal voltage
])
def test_every_code_of_a_two_winding_transformer(rows, z, t1, t2):
    _, snapshot, _ = imported(bus=BUSES[:2], gen=GEN[:1], transformer=rows)
    order = (1, 2) if rows[0].startswith("1") else (2, 1)
    np.testing.assert_allclose(seen(snapshot, *order), two_ratios(z, t1, t2), rtol=1e-12)


@pytest.mark.parametrize("code,values,g,b", [
    ("1,1,1", "0.002, -0.01", 0.002, -0.01),
    # 40 kW and 1 % of 50 MVA at 115 kV: seen from 110 kV base both shrink with the square of the voltage.
    ("1,1,2", "40000, 0.01", 4e-4 * (110 / 115) ** 2, -(((0.01 * 0.5) ** 2 - 4e-4**2) ** 0.5) * (110 / 115) ** 2),
])
def test_magnetising_admittance_sits_at_bus_one(code, values, g, b):
    _, snapshot, _ = imported(bus=BUSES[:2], gen=GEN[:1], transformer=transformer(code=code, magnetising=values, first="1.05, 115, 0, 60"))
    expected = two_ratios(0.01 + 0.08j, 1.05, 1.0) + np.diag([complex(g, b), 0])
    np.testing.assert_allclose(seen(snapshot, 1, 2), expected, rtol=1e-12)


THREE = ["2,1,3,'1 ',1,2,1,0,0,2,'T3',{status},1,1.0", "0.004, 0.10, 50, 0.006, 0.07, 25, 0.005, 0.18, 25, 1, 0", "0.98, 0, 30, 30", "1.05, 0, 0, 50", "1.02, 0, -30, 20"]


def three(status):
    return [THREE[0].format(status=status), *THREE[1:]]


def star():
    """Windings in the order of the file (20, 110, 10 kV), from the pairs 1-2, 2-3 and 3-1 on 100 MVA."""
    z12, z23, z31 = (0.004 + 0.10j) * 2, (0.006 + 0.07j) * 4, (0.005 + 0.18j) * 4
    legs = (z12 + z31 - z23) / 2, (z12 + z23 - z31) / 2, (z23 + z31 - z12) / 2
    return legs, (0.98 * np.exp(30j * RAD), 1.05, 1.02 * np.exp(-30j * RAD)), (z12, z23, z31)


def test_three_winding_transformer_in_any_order():
    legs, t, _ = star()
    y = np.zeros((4, 4), dtype=complex)
    for k in range(3):
        y[np.ix_([k, 3], [k, 3])] += two_ratios(legs[k], t[k], 1.0)
    expected = y[:3, :3] - np.outer(y[:3, 3], y[3, :3]) / y[3, 3]
    _, snapshot, rows = imported(transformer=three(1))
    np.testing.assert_allclose(seen(snapshot, 2, 1, 3), expected, rtol=1e-10)
    row = rows["transformer-2-1-3-1"]
    assert (row["hv"]["terminal"], row["sn_hv_mva"], row["sn_lv_mva"], row["sn_tv_mva"]) == ("bus-1", 50, 30, 20)


@pytest.mark.parametrize("status,a,b,pair", [(2, 0, 2, 2), (3, 0, 1, 0), (4, 1, 2, 1)])
def test_a_winding_out_of_service_leaves_the_other_two(status, a, b, pair):
    _, t, pairs = star()
    outcome, snapshot, rows = imported(transformer=three(status))
    buses = (2, 1, 3)
    np.testing.assert_allclose(seen(snapshot, buses[a], buses[b]), two_ratios(pairs[pair], t[a], t[b]), rtol=1e-10)
    assert not outcome.value["transformers_3w"] and any("two-winding transformer" in d.message for d in outcome.diagnostics)


def test_lines_loads_and_shunts():
    line = "1,-2,'A ',0.01,0.05,0.02, 60, 0, 0, 0.001, 0.002, 0.003, -0.004, 1, 2"
    loads = ["2,'1 ',1,1,1, 10, 5, 4, 2, 6, -3", "2,'2 ',0,1,1, 99, 99", "2,'3 ',1,1,1, -7, 1"]
    shunts = ["2,'1 ',1, 1.5, 12"]
    buses = [BUSES[0], BUSES[1].replace("20.0", "110.0")]
    outcome, snapshot, rows = imported(bus=buses, gen=GEN[:1], branch=[line, "1,2,'@1',0,0.0001,0,0,0,0,0,0,0,0,0"], load=loads, fixed=shunts)
    series = 1 / (0.01 + 0.05j)
    expected = np.array([[series + 0.01j + 0.001 + 0.002j, -series], [-series, series + 0.01j + 0.003 - 0.004j + 0.015 + 0.12j]])
    np.testing.assert_allclose(seen(snapshot, 1, 2), expected, rtol=1e-12)
    assert rows["line-1-2-A"]["max_current_ka"] == pytest.approx(60 / (3**0.5 * 110))
    assert rows["switch-1-2-1"]["closed"] is False
    assert (rows["load-2-1-impedance"]["p_mw"], rows["load-2-1-impedance"]["q_mvar"]) == (6, 3)  # YQ = -3 is inductive
    assert (rows["load-2-1-current"]["p_mw"], rows["load-2-1-current"]["q_mvar"]) == (4, 2)
    assert rows["load-2-2"]["out_of_service"] is True and rows["infeed-2-3"]["p_mw"] == 7
    assert rows["bus-1"]["name"] == "NORTH, A/B"


def test_tap_changer_keeps_the_present_ratio_and_the_limits():
    """0.9 to 1.1 in 33 positions is 0.00625 per step; 1.0375 lies on step 22 of 0 to 32."""
    control = "1.0375, 0, 0, 60, 0, 0, 1, 2, 1.1, 0.9, 1.02, 0.99, 33, 0"
    _, snapshot, rows = imported(bus=BUSES[:2], gen=GEN[:1], transformer=transformer(first=control))
    row = rows["transformer-1-2-1"]
    assert (row["tap_side"], row["tap_position"], row["tap_min"], row["tap_max"]) == ("hv", 0, -22, 10)
    assert row["tap_ratio"] * (1 + row["tap_max"] * row["tap_step_percent"] / 100) == pytest.approx(1.1)
    assert row["tap_controller"] == {"enabled": True, "controlled_terminal": "bus-2", "v_setpoint_pu": pytest.approx(1.005), "lower_pu": 0.99, "upper_pu": 1.02, "mode": "stepped"}
    np.testing.assert_allclose(seen(snapshot, 1, 2), two_ratios(0.01 + 0.08j, 1.0375, 1.0), rtol=1e-12)


def test_switched_shunts():
    banks = ["2, 1, 0, 1, 1.03, 0.98, 0, 100, '', 10, 4, 5", "3, 0, 0, 1, 1.0, 1.0, 0, 100, '', 7.5, 1, 7.5", "1, 1, 0, 1, 1.03, 0.98, 0, 100, '', 12, 2, 5, 1, 2"]
    outcome, _, rows = imported(switched=banks, transformer=three(1))
    bank = rows["switched-shunt-2"]
    assert (bank["q_mvar"], bank["steps_on"], bank["steps_max"]) == (-5, 2, 4)
    assert bank["shunt_controller"] == {"enabled": True, "controlled_terminal": "bus-2", "lower_pu": 0.98, "upper_pu": 1.03}
    assert rows["switched-shunt-3"]["q_mvar"] == -7.5 and "shunt_controller" not in rows["switched-shunt-3"]
    assert rows["switched-shunt-1"]["q_mvar"] == -12
    assert any("steps of different size" in d.message and "switched-shunt-1" in d.message for d in outcome.diagnostics)


def test_a_shared_remote_voltage_and_what_is_left_out():
    gen = [GEN[0], "3,'1 ', 5, 1, 8, -8, 0.99, 2, 20, 0, 0.2, 0.01, 0.1", "4,'1 ', 5, 1, 8, -8, 0.99, 2"]
    outcome, _, rows = imported(bus=[*BUSES, "4,'EAST', 10.0, 2, 1, 1, 1, 1.013, 0.0"], gen=gen, transformer=[*three(1), *transformer(i=1, j=4)],
                                dc=["'DC1', 1", "1, 2", "2, 2"], facts=["'F1', 1, 2"])
    assert rows["generator-4-1"]["v_setpoint_pu"] == 1.013 and "controlled_terminal" not in rows["generator-4-1"]
    text = " ".join(d.message for d in outcome.diagnostics if d.code == "NOT_IMPORTED")
    assert "Two-terminal DC lines. Their power is missing at both ends (1)" in text and "FACTS devices (1)" in text and "step-up transformer" in text
    alone, _, rows = imported(gen=gen[:2], transformer=three(1))
    assert rows["generator-3-1"]["controlled_terminal"] == "bus-2"


@pytest.mark.parametrize("name", ["case14", "case30", "case118"])
def test_public_cases_give_the_same_load_flow(name):
    """The MATPOWER rows of a public case, written as raw data."""
    _, bus, gen, branch, base = case_file(name)
    rows = {k: [] for k in SECTIONS}
    for r in bus:
        n = int(r[0])
        rows["bus"].append(f"{n},'B{n}',{r[9]!r},{int(r[1])},1,1,1,{r[7]!r},{r[8]!r}")
        rows["load"].append(f"{n},'1',1,1,1,{r[2]!r},{r[3]!r}")
        rows["fixed"].append(f"{n},'1',1,{r[4]!r},{r[5]!r}")
    for k, r in enumerate(gen):
        rows["gen"].append(f"{int(r[0])},'{k}',{r[1]!r},{r[2]!r},9999,-9999,{r[5]!r},0,100,0,1,0,0,1,1")
    for k, r in enumerate(branch):
        i, j = int(r[0]), int(r[1])
        if r[8] in (0, 1) and r[9] == 0 and bus[i - 1][9] == bus[j - 1][9]:
            rows["branch"].append(f"{i},{j},'{k}',{r[2]!r},{r[3]!r},{r[4]!r},0,0,0,0,0,0,0,1")
        else:
            tap = r[8] or 1.0
            half = r[4] / 2  # charging: at I behind the ratio as magnetising admittance, at J as a shunt
            rows["transformer"] += [f"{i},{j},0,'{k}',1,1,1,0,{half / tap**2!r},2,'T{k}',1,1,1", f"{r[2]!r},{r[3]!r},100", f"{tap!r},0,{r[9]!r},0", "1.0,0"]
            rows["fixed"].append(f"{j},'{k}',1,0,{half * base!r}")
    text = raw(head=f"0,{base!r},33,0,0,50").splitlines()[:3]
    for section in SECTIONS:
        text += [*(line.replace("np.float64(", "").replace(")", "") for line in rows[section]), "0 /"]
    outcome = import_network(f"{name}.raw", "\n".join(text))
    assert outcome.value is not None, [d.message for d in outcome.diagnostics]
    snapshot = compile_model(outcome.value).value
    found = solve_nr(snapshot, Options(1e-8, 50))
    order = [snapshot.terminal_to_node[f"bus-{int(r[0])}"] for r in bus]
    np.testing.assert_allclose(np.abs(found.voltage[order]), bus[:, 7], atol=1e-9)


@pytest.mark.parametrize("line,fields", [
    ("1,'A, b/c ',3 , ,5 / x", ["1", "A, b/c ", "3", "", "5"]), ("1 2, 3  4", ["1", "2", "3", "4"]), ("1,,3", ["1", "", "3"]), ("/ only", []), ("'x' 5", ["x", "5"]),
])
def test_free_format(line, fields):
    assert fields_of(line) == fields


@pytest.mark.parametrize("text,word", [
    (raw(head="0,100,35,0,0,50", bus=BUSES), "revision 35"),
    (raw(head="1,100,33,0,0,50", bus=BUSES), "changes another case"),
    (raw(), "no buses"),
    (raw(bus=[*BUSES, "x,'A',10,1"]), "line 7: field 1 should be a number"),
    (raw(bus=[*BUSES, "5,'A,10,1"]), "line 7: a quoted text does not end"),
    (raw(bus=BUSES, gen=GEN, load=["9,'1',1,1,1,5,5"]), "bus 9, which is not in the bus data"),
    (raw(bus=BUSES, gen=GEN, transformer=transformer(code="4,1,1")), "CW = 4"),
    (raw(bus=BUSES, gen=GEN, transformer=transformer(code="1,3,1", data="9000000, 0.08, 50")), "loses more than its impedance"),
    (raw(bus=BUSES, gen=GEN, transformer=transformer()[:3]), "needs 4 lines"),
    ("\n".join(raw(bus=BUSES).splitlines()[:8]), "ends before the transformer data"),
])
def test_what_cannot_be_read_is_refused_with_the_place(text, word):
    outcome = import_network("case.raw", text)
    assert outcome.value is None and word in outcome.diagnostics[0].message, outcome.diagnostics[0].message
