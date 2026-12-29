"""PowerFactory DGS text: every expected admittance is written out from the meaning of the fields (WP-3.45). The files are our own."""
import math

import numpy as np
import pytest
from qe_power.io import import_network
from qe_power.native.core import build_ybus, compile_model
from qe_power.native.loadflow.register import run_load_flow

GENERAL = "$$General;ID(a:40);Descr(a:40);Val(a:40)\n1;Version;5.0"
KV = {"10": 110.0, "11": 20.0, "12": 10.0}


def table(kind, columns, *rows):
    return "\n".join([f"$$" f"{kind};{columns}", *rows])


NET = table("ElmNet", "ID(a:40);loc_name(a:40);frnom(r)", "2;Mine;50")
TERMS = table("ElmTerm", "ID(a:40);loc_name(a:40);iUsage(i);uknom(r);outserv(i)", "10;Main;0;110;0", "11;Mill;0;20;0", "12;Pump;1;10;0")
GRID = table("ElmXnet", "ID(a:40);loc_name(a:40);bustp(a:2);usetp(r);phiini(r);snss(r);rntxn(r);snssmin(r);rntxnmin(r);outserv(i)", "20;Utility;SL;1.02;0;2000;0.1;1500;0.12;0")
TR2 = "ID(a:40);loc_name(a:40);typ_id(p);nntap(i);outserv(i);ntnum(i);ntrcn(i);usetp(r);usp_low(r);usp_up(r);t2ldc(i)"
TYP2 = "ID(a:40);loc_name(a:40);strn(r);utrn_h(r);utrn_l(r);uktr(r);pcutr(r);uk0tr(r);ur0tr(r);tr2cn_h(a:2);tr2cn_l(a:2);nt2ag(r);curmg(r);pfe(r);itapch(i);tap_side(i);dutap(r);phitr(r);nntap0(i);ntpmn(i);ntpmx(i)"


def cubicles(*rows):
    return table("StaCubic", "ID(a:40);loc_name(a:40);fold_id(p);obj_bus(i);obj_id(p)", *(f"{900 + k};C{k};{place};{side};{thing}" for k, (place, side, thing) in enumerate(rows)))


def file(*tables):
    return "\n\n".join(["* a comment line", GENERAL, NET, TERMS, GRID, *tables, ""])


def imported(text, name="case.dgs"):
    outcome = import_network(name, text)
    assert outcome.value is not None, [d.message for d in outcome.diagnostics]
    return outcome.value, {(d.code, d.message) for d in outcome.diagnostics}


def seen(model, *names):
    snapshot = compile_model(model)
    assert snapshot.value is not None, [d.message for d in snapshot.diagnostics]
    y, place = build_ybus(snapshot.value).toarray(), snapshot.value.terminal_to_node
    keep = [place[n] for n in names]
    rest = [k for k in range(len(y)) if k not in keep]
    held = [k for k in rest if abs(y[k]).sum() > 0]
    if held:
        y = y - y[:, held] @ np.linalg.solve(y[np.ix_(held, held)], y[held, :])
    return y[np.ix_(keep, keep)]


def transformer(type_row, element="30;T1;31;0;0;1;0;1;0;0;0"):
    return file(table("ElmTr2", TR2, element), table("TypTr2", TYP2, type_row), cubicles((10, 0, 20), (10, 0, 30), (11, 1, 30)))


def branch(z, t1=1, t2=1):
    """Ideal ratio t1 at the first terminal, z between, ideal ratio t2 at the second."""
    return np.array([[1 / abs(t1) ** 2, -1 / (np.conj(t1) * t2)], [-1 / (t1 * np.conj(t2)), 1 / abs(t2) ** 2]]) / z


# 40 MVA, uk 10 %, 160 kW: r = 0.004, z = 0.1 on 40 MVA, so 2.5 times that on 100 MVA
Z = (0.004 + 1j * math.sqrt(0.1 ** 2 - 0.004 ** 2)) * 100 / 40


@pytest.mark.parametrize("side,position,t1,t2", [(0, 3, 1 + 0.045, 1), (0, -2, 1 - 0.03, 1), (1, 3, 1, 1 + 0.045)])
def test_a_tap_multiplies_the_voltage_of_its_own_side(side, position, t1, t2):
    model, _ = imported(transformer(f"31;Type;40;110;20;10;160;0;0;YN;YN;0;0;0;1;{side};1.5;0;0;-8;8", f"30;T1;31;{position};0;1;0;1;0;0;0"))
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z, t1, t2), rtol=1e-9)


def test_rated_voltages_and_vector_group():
    model, _ = imported(transformer("31;Type;40;115;21;10;160;8;0,4;D;YN;11;0;0;0;0;0;0;0;0;0"))
    row, = model["types"]["transformer_2w"]
    assert row["vector_group"] == "Dyn11" and row["uk0_percent"] == 8 and row["ur0_percent"] == 0.4
    # Dyn11: the LV voltage leads by 30 degrees, so the ratio of HV to LV turns by 330
    t1, t2 = 115 / 110 * np.exp(1j * np.deg2rad(330)), 21 / 20
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z, t1, t2), rtol=1e-9)


def test_phase_shifter_keeps_ratio_and_angle():
    model, notes = imported(transformer("31;Type;40;110;20;10;160;0;0;YN;YN;0;0;0;1;0;1.5;60;0;-8;8", "30;T1;31;4;0;1;0;1;0;0;0"))
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z, 1 + 0.06 * np.exp(1j * np.pi / 3)), rtol=1e-9)
    assert any("phase-shifting" in text for _, text in notes)


def test_angle_without_extra_voltage_is_the_step():
    model, _ = imported(transformer("31;Type;40;110;20;10;160;0;0;YN;YN;0;0;0;1;0;0;-2;0;-8;8", "30;T1;31;4;0;1;0;1;0;0;0"))
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z, np.exp(-1j * np.deg2rad(8))), rtol=1e-9)


def test_no_load_current_and_iron_losses():
    model, _ = imported(transformer("31;Type;40;110;20;10;160;0;0;YN;YN;0;1.0;40;0;0;0;0;0;0;0"))
    y0 = (0.04 - 1j * math.sqrt(0.4 ** 2 - 0.04 ** 2)) / 100  # 1 % of 40 MVA and 40 kW, on 100 MVA
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z) + np.eye(2) * y0 / 2, rtol=1e-9)


def test_parallel_units_and_automatic_tap_changer():
    model, _ = imported(transformer("31;Type;40;110;20;10;160;0;0;YN;YN;0;0;0;1;0;1.5;0;0;-8;8", "30;T1;31;0;0;2;1;1,01;0,99;1,03;1"))
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(Z / 2), rtol=1e-9)
    control = model["transformers_2w"][0]["tap_controller"]
    assert (control["controlled_terminal"], control["v_setpoint_pu"], control["lower_pu"], control["upper_pu"]) == ("Mill", 1.01, 0.99, 1.03)


LINE = "ID(a:40);loc_name(a:40);typ_id(p);dline(r);fline(r);nlnum(i);outserv(i);inAir(i)"
TYPL = "ID(a:40);loc_name(a:40);uline(r);sline(r);InomAir(r);aohl_(a:3);rline(r);xline(r);rline0(r);xline0(r);rtemp(r)"


def two_at_20kv(charging, value, element="40;Feeder;41;2;0,9;2;0;0", switch=""):
    terms = table("ElmTerm", "ID(a:40);loc_name(a:40);uknom(r)", "10;Main;20", "11;Mill;20")
    kind = table("TypLne", f"{TYPL};{charging}(r)", f"41;XLPE;20;0,3;0,35;cab;0,2;0,1;0,8;0,4;90;{value}")
    return "\n\n".join([GENERAL, NET, terms, GRID, table("ElmLne", LINE, element), kind, cubicles((10, 0, 20), (10, 0, 40), (11, 1, 40)), switch, ""])


@pytest.mark.parametrize("charging,value,b", [("bline", "90", 90e-6), ("cline", "0,25", 2 * math.pi * 50 * 0.25e-6)])
def test_line_from_its_type(charging, value, b):
    model, _ = imported(two_at_20kv(charging, value))
    base = 20 ** 2 / 100
    z, y = (0.2 + 0.1j) * 2 / 2 / base, 1j * b * 2 * 2 * base
    np.testing.assert_allclose(seen(model, "Main", "Mill"), branch(z) + np.eye(2) * y / 2, rtol=1e-8)
    kind, = model["types"]["cable"]
    assert kind["max_current_ka"] == 0.3 and kind["end_temperature_celsius"] == 90 and kind["r0_ohm_per_km"] == 0.8
    assert math.isclose(model["lines"][0]["overrides"]["max_current_ka"], 0.27)


def test_open_switch_leaves_the_cable_alive_from_the_other_end():
    switch = table("StaSwitch", "ID(a:40);loc_name(a:40);fold_id(p);on_off(i);aUsage(a:4)", "950;Q1;901;1;cbk", "951;Q2;902;0;cbk")
    model, _ = imported(two_at_20kv("bline", "90", switch=switch))
    base = 20 ** 2 / 100
    z, y = (0.2 + 0.1j) * 2 / 2 / base, 90e-6j * 2 * 2 * base
    open_end = y / 2 + 1 / (z + 1 / (y / 2))
    np.testing.assert_allclose(seen(model, "Main"), [[open_end]], rtol=1e-8)
    assert [s["closed"] for s in model["switches"]] == [False]


def test_couplers_and_three_windings():
    windings = "ID(a:40);loc_name(a:40);strn3_h(r);strn3_m(r);strn3_l(r);utrn3_h(r);utrn3_m(r);utrn3_l(r);uktr3_h(r);uktr3_m(r);uktr3_l(r);pcut3_h(r);pcut3_m(r);pcut3_l(r);tr3cn_h(a:2);tr3cn_m(a:2);tr3cn_l(a:2);nt3ag_h(r);nt3ag_m(r);nt3ag_l(r);curm3(r);pfe(r);du3tp_h(r);ph3tr_h(r);n3tp0_h(i);n3tmn_h(i);n3tmx_h(i);du3tp_m(r);ph3tr_m(r);n3tp0_m(i);n3tmn_m(i);n3tmx_m(i)"
    model, _ = imported(file(table("ElmTr3", "ID(a:40);loc_name(a:40);typ_id(p);n3tap_h(i);n3tap_m(i);n3tap_l(i);nt3nm(i)", "50;T3;51;2;-1;0;1"),
                             table("TypTr3", windings, "51;Type;60;40;20;110;20;10;12;6;18;0;0;0;YN;YN;YN;0;0;0;0;0;1;0;0;-9;9;2,5;0;0;-2;2"),
                             cubicles((10, 0, 20), (10, 0, 50), (11, 1, 50), (12, 2, 50))))
    # Pairs on the smaller rating (40, 20, 20 MVA), brought to 100 MVA and split into the star
    hm, ml, lh = 0.12j * 100 / 40, 0.06j * 100 / 20, 0.18j * 100 / 20
    arms = [(hm + lh - ml) / 2, (hm + ml - lh) / 2, (ml + lh - hm) / 2]
    taps = [1.02, 0.975, 1.0]
    full = np.zeros((4, 4), complex)
    for k, (z, t) in enumerate(zip(arms, taps, strict=True)):
        full[np.ix_([k, 3], [k, 3])] += branch(z, t)
    expected = full[:3, :3] - np.outer(full[:3, 3], full[3, :3]) / full[3, 3]
    np.testing.assert_allclose(seen(model, "Main", "Mill", "Pump"), expected, rtol=1e-8, atol=1e-9)


LOAD = "ID(a:40);loc_name(a:40);typ_id(p);mode_inp(a:3);plini(r);qlini(r);slini(r);coslini(r);pf_recap(i);scale0(r);outserv(i)"
TYPD = "ID(a:40);loc_name(a:40);aP(r);bP(r);kpu0(r);kpu1(r);kpu(r);aQ(r);bQ(r);kqu0(r);kqu1(r);kqu(r)"
SOURCES = cubicles((10, 0, 20), (10, 0, 60))


@pytest.mark.parametrize("row,p,q", [("PQ;5;2;0;1;0;1;0", 5, 2), ("SC;0;0;10;0,8;0;1;0", 8, 6), ("PC;4;0;0;0,8;1;1;0", 4, -3), ("SP;3;0;5;1;0;0,5;0", 1.5, 2), ("QC;0;3;0;0,8;0;1;0", 4, 3)])
def test_two_values_give_the_load(row, p, q):
    model, _ = imported(file(table("ElmLod", LOAD, f"60;L1;;{row}"), SOURCES))
    load, = model["loads"]
    assert math.isclose(load["p_mw"], p) and math.isclose(load["q_mvar"], q)


@pytest.mark.parametrize("row,expected", [
    ("1;0;0;1;2;1;0;0;1;2", {"model": "constant_power"}),
    ("0,2;0,3;0;1;2;0;0;0;1;2", {"model": "zip", "p_zip": [0.5, 0.3, 0.2], "q_zip": [1, 0, 0]}),
    ("0;0;0;1;1,3;0;0;0;1;3", {"model": "exponential", "p_exponent": 1.3, "q_exponent": 3}),
])
def test_load_type(row, expected):
    model, _ = imported(file(table("ElmLod", LOAD, "60;L1;61;PQ;5;2;0;1;0;1;0"), table("TypLod", TYPD, f"61;Kind;{row}"), SOURCES))
    load, = model["loads"]
    for field, value in expected.items():
        assert load[field] == pytest.approx(value) if not isinstance(value, str) else load[field] == value


@pytest.mark.parametrize("columns,row,p,q", [
    ("shtype(i);ushnm(r);qrean(r)", "1;22;5", 0, 5 * (20 / 22) ** 2),  # a reactor consumes
    ("shtype(i);ushnm(r);qcapn(r)", "2;20;5", 0, -5),
    ("shtype(i);ushnm(r);rrea(r);xrea(r)", "1;20;0;80", 0, 5),
    ("shtype(i);ushnm(r);bcap(r);gparac(r)", "2;20;12500;250", 0.1, -5),
])
def test_shunts(columns, row, p, q):
    model, _ = imported(file(table("ElmShnt", f"ID(a:40);loc_name(a:40);{columns}", f"60;S1;{row}"), cubicles((10, 0, 20), (11, 0, 60))))
    shunt, = model["shunts"]
    assert math.isclose(shunt["p_mw"], p, abs_tol=1e-12) and math.isclose(shunt["q_mvar"], q)


SYM = "ID(a:40);loc_name(a:40);typ_id(p);ngnum(i);i_mot(i);pgini(r);qgini(r);usetp(r);q_min(r);q_max(r);av_mode(a:7);ip_ctrl(i);Pmin_uc(r);Pmax_uc(r)"
TYPS = "ID(a:40);loc_name(a:40);sgn(r);ugn(r);cosn(r);xdss(r);x2sy(r);x0sy(r);rstr(r)"


def test_machines_and_the_reference():
    text = "\n\n".join([GENERAL, NET, TERMS, table("ElmSym", SYM, "60;G1;61;2;0;8;1;1,03;-0,3;0,5;constv;0;0;12", "62;G2;61;1;0;5;2;1;0;0;constq;0;0;9999"),
                        table("TypSym", TYPS, "61;Gen;15;11;0,85;0,18;0,2;0,08;0,004"), cubicles((11, 0, 60), (11, 0, 62)), ""])
    model, notes = imported(text)
    first, second = model["synchronous_machines"]
    assert first["control"] == "slack" and any("no reference machine" in text for _, text in notes)
    assert (first["p_mw"], first["q_min_mvar"], first["q_max_mvar"], first["p_max_mw"]) == (16, -9, 15, 24)
    assert first["overrides"]["sn_mva"] == 30 and "p_max_mw" not in second and (second["p_mw"], second["q_mvar"]) == (5, 2)
    kind, = model["types"]["synchronous_machine"]
    assert (kind["xdss_pu"], kind["x2_pu"], kind["x0_pu"]) == (0.18, 0.2, 0.08) and math.isclose(kind["rdss_ohm"], 0.004 * 11 ** 2 / 15)


def test_grid_and_a_load_flow():
    model, _ = imported(file(table("ElmLod", LOAD, "60;L1;;PQ;5;2;0;1;0;1;0"), cubicles((10, 0, 20), (10, 0, 60))))
    grid, = model["external_grids"]
    assert (grid["s_sc_max_mva"], grid["rx_max"], grid["s_sc_min_mva"], grid["rx_min"], grid["v_setpoint_pu"]) == (2000, 0.1, 1500, 0.12, 1.02)
    command = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
               "automatic_shunt_adjustment": False, "load_voltage_dependency": True, "distributed_slack": "none", "tolerance_mva": 1e-6}
    result, problems = run_load_flow(model, command)
    assert not problems and result["status"] in ("converged", "partial")


def test_what_cannot_be_held_is_named():
    _, notes = imported(file(table("ElmVsc", "ID(a:40);loc_name(a:40)", "70;Link"), table("ElmLne", LINE, "40;Tower line;;2;1;1;0;0"), cubicles((10, 0, 20), (10, 0, 40), (11, 1, 40))))
    lost = [text for code, text in notes if code == "NOT_IMPORTED"]
    assert any("ElmVsc" in t and "Link" in t for t in lost) and any("Tower line" in t for t in lost)


def test_names_decimal_points_and_versions():
    text = file(cubicles((10, 0, 20)))
    point, _ = imported(text.replace("1.02", "1,02"))
    assert point["external_grids"][0]["v_setpoint_pu"] == 1.02
    newer, _ = imported(text.replace("ID(a:40)", "FID(a:40);OP(a:1)").replace("\n1;Version", "\n1;C;Version").replace("\n2;Mine", "\n2;C;Mine").replace("\n20;", "\n20;C;").replace("\n900;", "\n900;C;").replace("\n10;", "\n10;C;").replace("\n11;", "\n11;C;").replace("\n12;", "\n12;C;"))
    assert [t["id"] for t in newer["terminals"]] == ["Main", "Mill", "Pump"]
    twice, _ = imported(text.replace("11;Mill", "11;Main"))
    assert len({t["id"] for t in twice["terminals"]}) == 3


@pytest.mark.parametrize("text,words", [
    (GENERAL, "no terminals"),
    (file(cubicles((10, 0, 20))).replace("110;0", "110"), "columns"),
    (file(cubicles((10, 0, 20))).replace("Main;0;110", "Main;0;high"), "number"),
    (file(cubicles((10, 0, 20))).replace("Mine;50", "Mine;16,7"), "50 or 60"),
])
def test_bad_files_are_refused_with_a_reason(text, words):
    outcome = import_network("case.dgs", text)
    assert outcome.value is None and words in outcome.diagnostics[0].message
