"""All fault types against a phase-by-phase model, hand arithmetic and pandapower."""
import copy
import math

import numpy as np
import pytest
from phase_model import PhaseModel
from qe_core.studies.shortcircuit import validate_shortcircuit_result
from qe_power.adapters.pandapower.authored_faults import earthed_transformer
from qe_power.native.fault import run_short_circuit

KINDS = ("three_phase", "phase_to_phase", "phase_to_earth", "two_phase_to_earth")
SOLID, ISOLATED = {"earthing": "solid"}, {"earthing": "isolated"}


def command(kind="phase_to_earth", **more):
    return {"schema_version": "1.0.0", "id": "sc", "method": "classical_no_load", "fault_type": kind, "case": "max",
            "voltage_pu": 1.0, "terminal_ids": None} | more


def empty(levels):
    lists = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines",
             "static_generators", "external_grids", "shunts", "series_reactors", "earthing_transformers", "scenarios")
    return {key: [] for key in lists} | {
        "schema_version": "1.1.0", "network_id": "t", "base_mva": 100, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
        "terminals": [{"id": k, "name": k, "grid_id": "g", "nominal_kv": kv, "phase_technology": "ABC", "usage": "busbar"} for k, kv in levels.items()]}


def add(network, kind, name, **fields):
    network[kind].append({"id": name, "name": name, **fields})


def at(name):
    return {"terminal": name}


def grid(network, model, bus, mva=1500, rx=0.12, x2=0.95, x0=1.4, r0=0.25):
    add(network, "external_grids", "utility", bus=at(bus), control="slack", v_setpoint_pu=1, s_sc_max_mva=mva, rx_max=rx,
        x2x1_max=x2, x0x1_max=x0, r0x0_max=r0)
    x = model.v * model.kv[bus] ** 2 / mva / math.hypot(1, rx)
    z1 = complex(rx * x, x)
    model.machine(bus, complex(r0 * x0 * x, x0 * x), z1, z1 * x2, 0)


def transformer(network, model, name, hv, lv, group, kinds, mva, uk, ur, neutrals, angle=0):
    """uk0 = uk, which is what three separate single-phase units have."""
    row = {"neutral_" + side: ({"earthing": "impedance", "r_ohm": z.real, "x_ohm": z.imag} if z else SOLID) if z is not None else ISOLATED
           for side, z in neutrals.items()}
    vh, vl = model.kv[hv], model.kv[lv]
    add(network, "transformers_2w", name, hv=at(hv), lv=at(lv), model="direct", sn_mva=mva, vn_hv_kv=vh, vn_lv_kv=vl, uk_percent=uk,
        pcu_kw=ur * mva * 10, uk0_percent=uk, ur0_percent=ur, vector_group=group, **row)
    leg = complex(ur, math.sqrt(uk ** 2 - ur ** 2)) / 200
    model.bank([(hv, kinds[0], vh, leg, neutrals.get("hv")), (lv, kinds[1], vl, leg, neutrals.get("lv"))], mva)


def plant(voltage=1.0):
    """66/11/0.4 kV: solid grid neutral, resistor-earthed 11 kV through an earthing transformer, generator and motor."""
    levels = {"H": 66, "M": 11, "F": 11, "L": 0.4}
    network, model = empty(levels), PhaseModel(voltage)
    for name, kv in levels.items():
        model.bus(name, kv)
    grid(network, model, "H")
    transformer(network, model, "T1", "H", "M", "YNd11", ("Y0", "D-"), 20, 10, 0.5, {"hv": 0})
    add(network, "earthing_transformers", "NEC", bus=at("M"), r0_ohm=0.4, x0_ohm=3.0, neutral={"earthing": "impedance", "r_ohm": 20, "x_ohm": 0})
    # Only its zero-sequence path matters: three equal currents through r0 + j x0, meeting in the 20 ohm resistor.
    star = model.node(("nec", 0))
    y = np.linalg.inv(np.eye(3) * complex(0.4, 3.0))
    model.between((model.three("M"), [star] * 3), y @ (np.ones((3, 3)) / 3))
    model.earth(star, 20)
    for name, km in (("C1", 1.2), ("C2", 2.0)):
        add(network, "lines", name, **{"from": at("M"), "to": at("F")}, model="direct", length_km=km, r_ohm_per_km=0.12, x_ohm_per_km=0.1,
            r0_ohm_per_km=0.7, x0_ohm_per_km=0.35, b0_us_per_km=90)
        model.line("M", "F", complex(0.7, 0.35) * km, complex(0.12, 0.1) * km, 90e-6 * km)
    transformer(network, model, "T2", "F", "L", "Dyn11", ("D+", "Y0"), 1.6, 6, 1, {"lv": 0})
    add(network, "synchronous_machines", "G", bus=at("M"), control="pq", p_mw=1, q_mvar=0, sn_mva=6, vn_kv=11, xdss_pu=0.15, rdss_ohm=0.1,
        x2_pu=0.18, x0_pu=0.07, neutral={"earthing": "impedance", "r_ohm": 6, "x_ohm": 1})
    rated = 121 / 6
    model.machine("M", complex(0.1, 0.07 * rated), complex(0.1, 0.15 * rated), complex(0.1, 0.18 * rated), complex(6, 1), 30)
    add(network, "asynchronous_machines", "P", bus=at("L"), p_mw=0.2, q_mvar=0.1, vn_kv=0.4, sn_mva=0.3, locked_rotor_current_ratio=6, locked_rotor_rx=0.4)
    x = 0.16 / 0.3 / 6 / math.hypot(1, 0.4)
    model.machine("L", 1j, complex(0.4 * x, x), complex(0.4 * x, x), None, 60)
    return network, model


def star_star(clock):
    """110/33 kV with both star points earthed, one through a reactor: zero sequence passes through."""
    levels = {"H": 110, "S": 33, "E": 33}
    network, model = empty(levels), PhaseModel()
    for name, kv in levels.items():
        model.bus(name, kv)
    grid(network, model, "H", 4000)
    transformer(network, model, "T", "H", "S", f"YNyn{clock}", ("Y0", f"Y{clock}"), 40, 12, 0.4, {"hv": 2j, "lv": 1 + 3j})
    add(network, "lines", "O", **{"from": at("S"), "to": at("E")}, model="direct", length_km=10, r_ohm_per_km=0.2, x_ohm_per_km=0.38,
        r0_ohm_per_km=0.35, x0_ohm_per_km=1.4, b0_us_per_km=1.7)
    model.line("S", "E", complex(3.5, 14), complex(2, 3.8), 17e-6)
    return network, model


def isolated():
    """11 kV cable network with no earthed neutral at all."""
    levels = {"H": 66, "M": 11, "F": 11}
    network, model = empty(levels), PhaseModel()
    for name, kv in levels.items():
        model.bus(name, kv)
    grid(network, model, "H")
    transformer(network, model, "T1", "H", "M", "YNd1", ("Y0", "D+"), 20, 10, 0.5, {"hv": 0})
    add(network, "lines", "C", **{"from": at("M"), "to": at("F")}, model="direct", length_km=5, r_ohm_per_km=0.12, x_ohm_per_km=0.1,
        r0_ohm_per_km=0.7, x0_ohm_per_km=0.35, b0_us_per_km=100)
    model.line("M", "F", complex(3.5, 1.75), complex(0.6, 0.5), 500e-6)
    return network, model


def three_windings():
    levels = {"H": 132, "S": 33, "U": 11}
    network, model = empty(levels), PhaseModel()
    for name, kv in levels.items():
        model.bus(name, kv)
    grid(network, model, "H", 5000)
    legs = (0.002 + 0.09j, 0.002 + 0.01j, 0.003 + 0.06j)
    data = {}
    for pair, a, b in (("hl", 0, 1), ("ht", 0, 2), ("lt", 1, 2)):
        z = legs[a] + legs[b]
        data |= {f"r_{pair}_pu": z.real, f"x_{pair}_pu": z.imag, f"r0_{pair}_pu": z.real, f"x0_{pair}_pu": z.imag}
    add(network, "transformers_3w", "W", hv=at("H"), lv=at("S"), tv=at("U"), model="direct", vector_group="YNyn0d11", sn_hv_mva=60, sn_lv_mva=60,
        sn_tv_mva=60, vn_hv_kv=132, vn_lv_kv=33, vn_tv_kv=11, neutral_hv=SOLID, neutral_lv={"earthing": "impedance", "r_ohm": 0, "x_ohm": 5}, **data)
    model.bank([("H", "Y0", 132, legs[0], 0), ("S", "Y0", 33, legs[1], 5j), ("U", "D-", 11, legs[2], None)], 60)
    return network, model


CASES = {"plant": plant, "plant at 1.1 pu": lambda: plant(1.1), "YNyn0": lambda: star_star(0), "YNyn6": lambda: star_star(6),
         "isolated": isolated, "three windings": three_windings}


def solve(network, **options):
    result, notes = run_short_circuit(network, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_shortcircuit_result(result) == []
    return {f["terminal_id"]: f for f in result["faults"]}


def value(phasor):
    return phasor["magnitude"] * np.exp(1j * np.radians(phasor["degree"]))


@pytest.mark.parametrize("zf", [0j, 0.3 + 0.1j])
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", CASES)
def test_every_fault_agrees_with_the_phase_model(name, kind, zf):
    network, model = CASES[name]()
    faults = solve(network, kind=kind, voltage_pu=model.v, fault_r_ohm=zf.real, fault_x_ohm=zf.imag)
    for bus, fault in faults.items():
        currents, volts = model.fault(bus, kind, zf)
        own = np.array([value(fault["currents"][p]) for p in ("i_a", "i_b", "i_c")])
        size = max(abs(currents))
        np.testing.assert_allclose(abs(own), abs(currents), atol=2e-6 * size + 1e-9, err_msg=f"{bus} currents")
        assert abs(sum(own)) == pytest.approx(abs(sum(currents)), abs=2e-6 * size + 1e-9)
        for row in fault["remaining_voltages"]:
            own_v = [row["va_pu"], row["vb_pu"], row["vc_pu"]]
            np.testing.assert_allclose(own_v, volts[row["terminal_id"]], atol=2e-5, err_msg=f"fault at {bus}, voltage at {row['terminal_id']}")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", CASES)
def test_contributions_add_up_in_every_phase(name, kind):
    network, model = CASES[name]()
    for fault in solve(network, kind=kind, voltage_pu=model.v).values():
        for phase in ("i_a", "i_b", "i_c", "earth"):
            total = sum(value(c["currents"][phase]) for c in fault["contributions"])
            assert abs(total - value(fault["currents"][phase])) < 1e-9 * max(fault["ik_ka"], 1e-3)


def test_resistor_earthing_by_hand():
    """11 kV behind a delta, earthed through a resistor: the earth fault is set by 3 Rn alone, nearly."""
    network, _ = isolated()
    network["earthing_transformers"] = [{"id": "NEC", "name": "NEC", "bus": at("M"), "r0_ohm": 0, "x0_ohm": 2,
                                         "neutral": {"earthing": "impedance", "r_ohm": 20, "x_ohm": 0}}]
    network["lines"][0]["b0_us_per_km"] = 0
    fault = solve(network, terminal_ids=["M"])["M"]
    x = 121 / 1500 / math.hypot(1, 0.12)
    grid1 = complex(0.12 * x, x)
    t = 121 / 20 * complex(0.005, math.sqrt(0.1 ** 2 - 0.005 ** 2))
    total = grid1 + t + 0.95 * grid1 + t + 2j + 3 * 20
    assert fault["ik_earth_ka"] == pytest.approx(3 * 11 / math.sqrt(3) / abs(total), rel=1e-12)
    assert fault["ik_earth_ka"] == pytest.approx(11 / math.sqrt(3) / 20, rel=0.02)
    assert fault["z0"]["r_ohm"] == pytest.approx(60, rel=1e-12)


def test_isolated_network_draws_charging_current_only_and_healthy_phases_rise():
    fault = solve(isolated()[0], terminal_ids=["M"])["M"]
    assert fault["ik_earth_ka"] == pytest.approx(3 * 500e-6 * 11 / math.sqrt(3), rel=1e-2)
    volts = next(v for v in fault["remaining_voltages"] if v["terminal_id"] == "M")
    assert volts["va_pu"] == pytest.approx(0, abs=1e-9)
    assert volts["vb_pu"] == pytest.approx(math.sqrt(3), rel=1e-2)


def test_star_star_with_one_earthed_side_uses_the_magnetising_path():
    network, _ = star_star(0)
    row = network["transformers_2w"][0]
    row |= {"neutral_hv": ISOLATED}
    result, notes = run_short_circuit(network, command(terminal_ids=["S"]))
    assert result is None and any("x0_magnetising_pu" in d.message for d in notes)
    row["x0_magnetising_pu"] = 0.8
    network["lines"][0]["out_of_service"] = True
    fault = solve(network, terminal_ids=["S"])["S"]
    own = 33 ** 2 / 40 * complex(0.004, math.sqrt(0.12 ** 2 - 0.004 ** 2))
    z0 = own / 2 + 0.8j * 33 ** 2 / 40 + 3 * (1 + 3j)
    assert complex(fault["z0"]["r_ohm"], fault["z0"]["x_ohm"]) == pytest.approx(z0, rel=1e-12)


def test_agrees_with_pandapower_for_phase_to_earth():
    network, reference = earthed_transformer()
    faults = solve(network, voltage_pu=1.1)
    for name, current in reference["1ph"].items():
        assert faults[name]["ik_ka"] == pytest.approx(current, rel=1e-6), name
    faults = solve(network, kind="phase_to_phase", voltage_pu=1.1)
    for name, current in reference["2ph"].items():
        assert faults[name]["ik_ka"] == pytest.approx(current, rel=1e-6), name


@pytest.mark.parametrize("place,change,element,word", [
    ("M", lambda n: n["lines"][0].pop("r0_ohm_per_km"), "C1", "r0_ohm_per_km"),
    ("M", lambda n: n["synchronous_machines"][0].pop("neutral"), "G", "neutral"),
    ("M", lambda n: n["synchronous_machines"][0].pop("x2_pu"), "G", "x2_pu"),
    ("L", lambda n: n["transformers_2w"][1].pop("neutral_lv"), "T2", "neutral_lv"),
    ("L", lambda n: n["transformers_2w"][1].pop("uk0_percent"), "T2", "uk0_percent"),
    ("H", lambda n: n["external_grids"][0].pop("x0x1_max"), "utility", "x0x1_max"),
    ("L", lambda n: n["asynchronous_machines"][0].pop("locked_rotor_current_ratio"), "P", "locked_rotor_current_ratio"),
])
def test_missing_data_stops_the_study_and_names_the_field(place, change, element, word):
    network, _ = plant()
    change(network)
    result, notes = run_short_circuit(network, command(terminal_ids=[place]))
    assert result is None
    assert any(d.element_ref["element_id"] == element and word in d.message for d in notes), [d.message for d in notes]


def test_data_behind_a_delta_is_not_asked_for():
    """An 11 kV earth fault cannot see the zero sequence of the 66 kV grid or the 0.4 kV star point."""
    network, _ = plant()
    before = solve(network, terminal_ids=["M"])["M"]["ik_ka"]
    del network["external_grids"][0]["x0x1_max"], network["transformers_2w"][1]["uk0_percent"]
    assert solve(network, terminal_ids=["M"])["M"]["ik_ka"] == before


def test_unknown_charging_is_an_error_when_it_is_the_whole_current_and_a_warning_otherwise():
    network, _ = isolated()
    del network["lines"][0]["b0_us_per_km"]
    result, notes = run_short_circuit(network, command(terminal_ids=["F"]))
    assert result is None and any("b0" in d.message for d in notes)
    network, _ = plant()
    del network["lines"][0]["b0_us_per_km"]
    result, notes = run_short_circuit(network, command(terminal_ids=["F"]))
    assert result is not None and any(d.code == "CHARGING_NEGLECTED" and "C1" in d.message for d in notes)


def test_minimum_leaves_motors_and_converters_out_and_maximum_adds_the_limit_current():
    network, _ = plant()
    network["external_grids"][0] |= {"s_sc_min_mva": 1500, "rx_min": 0.12}
    network["asynchronous_machines"][0].pop("locked_rotor_current_ratio")
    low = solve(network, kind="three_phase", case="min", terminal_ids=["L"])["L"]
    assert {s["element_id"] for s in low["sources"]} == {"utility", "G"}
    network, _ = isolated()
    plain = solve(network, kind="three_phase", terminal_ids=["M"])["M"]
    add(network, "static_generators", "PV", bus=at("M"), p_mw=5, q_mvar=0, control="pq", sn_mva=6, max_fault_current_pu=1.2)
    fault = solve(network, kind="three_phase", terminal_ids=["M"])["M"]
    injected = 1.2 * 6 / math.sqrt(3) / 11
    expected = value(plain["currents"]["i_a"]) - 1j * injected
    assert value(fault["currents"]["i_a"]) == pytest.approx(expected, rel=1e-9)


def test_solid_earthing_equals_a_very_small_impedance():
    network, _ = plant()
    solid = solve(network, terminal_ids=["L"])["L"]["ik_ka"]
    other = copy.deepcopy(network)
    other["transformers_2w"][1]["neutral_lv"] = {"earthing": "impedance", "r_ohm": 1e-12, "x_ohm": 0}
    assert solve(other, terminal_ids=["L"])["L"]["ik_ka"] == pytest.approx(solid, rel=1e-8)


def test_a_large_study_lists_fewer_voltages_and_says_so(monkeypatch):
    network, _ = plant()
    monkeypatch.setattr("qe_power.native.fault.VOLTAGE_ROWS", 15)
    result, notes = run_short_circuit(network, command())
    assert all([v["terminal_id"] for v in f["remaining_voltages"]] == [f["terminal_id"]] for f in result["faults"])
    assert any(d.code == "VOLTAGES_SHORTENED" for d in notes)
    result, notes = run_short_circuit(network, command(terminal_ids=["M"]))
    assert len(result["faults"][0]["remaining_voltages"]) == 4 and not notes
