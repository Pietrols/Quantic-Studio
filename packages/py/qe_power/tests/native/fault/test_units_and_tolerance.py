"""Power station units, impedance tolerance, the low-voltage factor of the corrections and switch ratings (CC-17)."""
import copy
import math

import pytest
from qe_core.power import validate_network_v1
from qe_core.studies.shortcircuit import validate_shortcircuit_command, validate_shortcircuit_result
from qe_power.adapters.pandapower.authored_faults import iec_plant, power_station
from qe_power.native.core import prepare
from qe_power.native.core.equipment import with_tolerance
from qe_power.native.fault import run_short_circuit
from qe_power.native.loadflow.register import run_load_flow

FLOW = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
        "automatic_shunt_adjustment": False, "load_voltage_dependency": False, "distributed_slack": "none"}


def command(case="max", kind="three_phase", **more):
    return {"schema_version": "1.0.0", "id": "iec", "method": "iec60909", "fault_type": kind, "case": case, "terminal_ids": None,
            "lv_tolerance_percent": 10, "t_min_s": 0.1, "duration_s": 1} | more


def solve(network, **options):
    result, notes = run_short_circuit(network, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_shortcircuit_result(result) == []
    return result, {f["terminal_id"]: f for f in result["faults"]}


@pytest.mark.parametrize("reach", [0, 0.05])
@pytest.mark.parametrize("taps", [True, False])
@pytest.mark.parametrize("case", ["max", "min"])
def test_units_agree_with_pandapower_on_both_sides(case, taps, reach):
    model, reference = power_station(case, taps, reach)
    result, faults = solve(model, case=case)
    for k in range(3):
        assert faults[f"n{k}"]["ik_ka"] == pytest.approx(reference.ikss_ka[k], rel=1e-9), k
        assert faults[f"n{k}"]["iec"]["ip_ka"] == pytest.approx(reference.ip_ka[k], rel=1e-9), k
    assert faults["n2"]["iec"]["c"] == pytest.approx(1.1 if case == "max" else 1.0)
    assert any("unit" in text for text in result["assumptions"])


def test_the_factor_of_a_unit_by_hand():
    model, _ = power_station("max", True)
    result, _ = solve(model, terminal_ids=["n0"])
    x_transformer = math.sqrt(0.12 ** 2 - 0.004 ** 2)
    k_s = (110 / 10.5 * 10.5 / 115) ** 2 * 1.1 / (1 + (0.17 - x_transformer) * math.sqrt(1 - 0.85 ** 2))
    assert {(f["element_id"], f["factor"]): f["value"] for f in result["factors"]} == {("UT", "KS"): pytest.approx(k_s, rel=1e-12), ("G", "KS"): pytest.approx(k_s, rel=1e-12)}


def test_order_and_choice_of_places_do_not_change_a_current():
    model, _ = power_station("max", True)
    _, every = solve(model)
    result, some = solve(model, terminal_ids=["n2", "n0"])
    assert [f["terminal_id"] for f in result["faults"]] == ["n2", "n0"]
    assert all(some[t]["ik_ka"] == every[t]["ik_ka"] for t in some)


def test_auxiliaries_belong_to_the_generator_side():
    """A cable to an auxiliary busbar: its fault follows from the current at the generator and the cable alone."""
    model, _ = power_station("max", True)
    model["terminals"].append(model["terminals"][2] | {"id": "aux", "name": "aux"})
    model["lines"].append({"id": "K", "name": "K", "from": {"terminal": "n2"}, "to": {"terminal": "aux"}, "model": "direct", "length_km": 0.1, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.1})
    _, faults = solve(model)
    behind, volts = faults["n2"]["z1"], 1.1 * 10.5 / math.sqrt(3)
    expected = volts / abs(complex(behind["r_ohm"] + 0.01, behind["x_ohm"] + 0.01))
    assert faults["aux"]["ik_ka"] == pytest.approx(expected, rel=1e-9)


def bypass(model):
    model["lines"].append({"id": "round", "name": "round", "from": {"terminal": "n0"}, "to": {"terminal": "n1"}, "model": "direct", "length_km": 1, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.1})
    model["transformers_2w"].append(copy.deepcopy(model["transformers_2w"][0]) | {"id": "second", "power_station_unit": False})


@pytest.mark.parametrize("change,word", [
    (lambda m: m["synchronous_machines"][0].pop("power_station_transformer_id"), "names this unit transformer"),
    (lambda m: m["synchronous_machines"][0].update(power_station_transformer_id="none"), "not a two-winding transformer"),
    (lambda m: m["synchronous_machines"][0].update(bus={"terminal": "n0"}), "does not reach the LV side"),
    (bypass, "another path"),
    (lambda m: m["synchronous_machines"].append(copy.deepcopy(m["synchronous_machines"][0]) | {"id": "G2"}), "already belongs"),
])
def test_a_wrong_unit_is_refused_by_name(change, word):
    model, _ = power_station("max", True)
    change(model)
    result, notes = run_short_circuit(model, command())
    assert result is None and any(word in d.message for d in notes)


def test_tolerance_is_pessimistic_in_every_study():
    """The same network with impedances written out by hand must give the same answer."""
    for case, factor in (("max", 0.9), ("min", 1.1)):
        toleranced, _ = iec_plant(case, generator=False)
        by_hand = copy.deepcopy(toleranced)
        toleranced["transformers_2w"][1]["impedance_tolerance_percent"] = 10
        for field in ("uk_percent", "pcu_kw", "uk0_percent", "ur0_percent"):
            by_hand["transformers_2w"][1][field] *= factor
        for kind in ("three_phase", "phase_to_earth"):
            changed, faults = solve(toleranced, case=case, kind=kind)
            _, expected = solve(by_hand, case=case, kind=kind)
            assert faults["n3"]["ik_ka"] == pytest.approx(expected["n3"]["ik_ka"], rel=1e-12)
            assert any("tolerance" in text for text in changed["assumptions"])
    by_hand["loads"] = toleranced["loads"] = [{"id": "Z", "name": "Z", "bus": {"terminal": "n3"}, "model": "constant_power", "p_mw": 0.5, "q_mvar": 0.2}]
    flows = [run_load_flow(n, FLOW)[0]["terminals"][3]["vm_pu"] for n in (toleranced, by_hand)]
    assert flows[0] == pytest.approx(flows[1], rel=1e-12)


def test_tolerance_comes_from_the_type_and_an_override():
    model, _ = iec_plant("max")
    row = model["transformers_2w"][0]
    model["types"]["transformer_2w"] = [{"id": "TT", "name": "TT", "impedance_tolerance_percent": 7.5} | {k: row.pop(k) for k in ("sn_mva", "vn_hv_kv", "vn_lv_kv", "uk_percent", "pcu_kw")}]
    row.update(model="type", type_id="TT")
    assert validate_network_v1(model) == []
    assert with_tolerance(model, 1)["transformers_2w"][0]["uk_percent"] == pytest.approx(11 * 1.075)
    row["overrides"] = {"impedance_tolerance_percent": 0}
    assert with_tolerance(model, 1)["transformers_2w"][0]["uk_percent"] == 11
    assert model["types"]["transformer_2w"][0]["uk_percent"] == 11  # the stored network never changes


def test_three_winding_pairs_all_get_the_tolerance():
    pairs = {f"{p}_{s}_pu": v for s, v in (("hl", 0.1), ("ht", 0.12), ("lt", 0.07)) for p in "rx"}
    model, _ = iec_plant("max")
    model["terminals"].append(model["terminals"][2] | {"id": "n4", "name": "n4"})
    model["transformers_3w"] = [{"id": "W", "name": "W", "hv": {"terminal": "n0"}, "lv": {"terminal": "n1"}, "tv": {"terminal": "n4"}, "model": "direct", "sn_hv_mva": 20, "sn_lv_mva": 20,
                                 "sn_tv_mva": 20, "vn_hv_kv": 110, "vn_lv_kv": 20, "vn_tv_kv": 20, "impedance_tolerance_percent": 10} | pairs]
    changed = with_tolerance(model, -1)["transformers_3w"][0]
    assert {k: changed[k] for k in pairs} == {k: pytest.approx(0.9 * v) for k, v in pairs.items()}
    assert prepare(model).value.branches[-1].series_z_pu.imag == pytest.approx(1.1 * (0.12 + 0.07 - 0.1) / 2 * 5)


def test_the_low_voltage_factor_of_the_corrections():
    """KT of a transformer that feeds 0.4 kV takes the chosen cmax; the fault itself keeps c of the network."""
    model, _ = iec_plant("max", generator=False)
    plain, before = solve(model)
    chosen, after = solve(model, lv_correction_c_max=1.05)
    factor = [{(f["element_id"], f["factor"]): f["value"] for f in r["factors"]} for r in (plain, chosen)]
    assert factor[1]["T2", "KT"] == pytest.approx(factor[0]["T2", "KT"] * 1.05 / 1.1)
    assert factor[1]["T1", "KT"] == factor[0]["T1", "KT"]  # its low-voltage side is 20 kV
    assert after["n3"]["ik_ka"] > before["n3"]["ik_ka"] and after["n3"]["iec"]["c"] == 1.1
    assert after["n2"]["ik_ka"] == pytest.approx(before["n2"]["ik_ka"], rel=1e-12)
    assert any("1.05" in text for text in chosen["assumptions"])
    classical = {"schema_version": "1.0.0", "id": "c", "method": "classical_no_load", "fault_type": "three_phase", "case": "max", "terminal_ids": None, "voltage_pu": 1, "lv_correction_c_max": 1.05}
    assert validate_shortcircuit_command(classical)


def test_switch_ratings_are_checked_against_the_busbar_current():
    model, _ = iec_plant("max", generator=False)
    model["terminals"].append(model["terminals"][2] | {"id": "feeder", "name": "feeder"})
    model["switches"] = [{"id": "CB", "name": "CB", "from": {"terminal": "n2"}, "to": {"terminal": "feeder"}, "kind": "circuit_breaker", "closed": True}]
    _, faults = solve(model, terminal_ids=["n2"])
    fault = faults["n2"]
    model["switches"][0] |= {"rated_making_ka": fault["iec"]["ip_ka"] * 1.25, "rated_breaking_ka": fault["iec"]["ib_ka"] / 2, "rated_short_time_ka": fault["iec"]["ith_ka"], "rated_short_time_s": 0.25}
    result, _ = solve(model, terminal_ids=["n2"])
    checks = {c["check"]: c for c in result["equipment_checks"]}
    assert checks["making"]["used_percent"] == pytest.approx(80) and checks["making"]["sufficient"]
    assert checks["breaking"]["used_percent"] == pytest.approx(200) and not checks["breaking"]["sufficient"]
    # Rated for a quarter of the time, so half of the current is allowed for the same heat.
    assert checks["short_time"]["used_percent"] == pytest.approx(200)
    longer = copy.deepcopy(model)
    longer["switches"][0]["rated_short_time_s"] = 3
    result, _ = solve(longer, terminal_ids=["n2"])
    assert {c["check"]: c["used_percent"] for c in result["equipment_checks"]}["short_time"] == pytest.approx(100)
    for options in ({"case": "min"}, {"kind": "phase_to_phase"}):
        assert solve(model, terminal_ids=["n2"], **options)[0]["equipment_checks"] == []


def test_an_unknown_breaking_current_is_judged_by_the_initial_one():
    """Without the size of the motor its decay is unknown; Ik'' is then the safe figure."""
    model, _ = iec_plant("max", generator=False)
    model["terminals"].append(model["terminals"][2] | {"id": "feeder", "name": "feeder"})
    model["switches"] = [{"id": "CB", "name": "CB", "from": {"terminal": "feeder"}, "to": {"terminal": "n2"}, "kind": "circuit_breaker", "closed": False, "rated_breaking_ka": 10}]
    model["asynchronous_machines"] = [{"id": "M", "name": "M", "bus": {"terminal": "n2"}, "p_mw": 5, "q_mvar": 2, "sn_mva": 6, "vn_kv": 20, "locked_rotor_current_ratio": 6, "locked_rotor_rx": 0.1}]
    result, faults = solve(model)
    check, = result["equipment_checks"]
    assert faults["n2"]["iec"]["ib_ka"] is None
    assert check["terminal_id"] == "n2" and check["duty_ka"] == faults["n2"]["ik_ka"] and "decay" in check["note"]


def test_a_warm_line_drops_more_voltage_but_does_not_limit_the_largest_fault():
    """R at 70 degC is 1.2 times R at 20 degC. Written out by hand, the same network gives the same answers."""
    warm, _ = iec_plant("max", generator=False)
    cold = copy.deepcopy(warm)
    warm["lines"][0]["operating_temperature_celsius"] = 70
    by_hand = copy.deepcopy(cold)
    by_hand["lines"][0]["r_ohm_per_km"] *= 1.2
    for network in (warm, cold, by_hand):
        network["loads"] = [{"id": "Z", "name": "Z", "bus": {"terminal": "n2"}, "model": "constant_power", "p_mw": 8, "q_mvar": 3}]
    volts = [run_load_flow(n, FLOW)[0]["terminals"][2]["vm_pu"] for n in (warm, by_hand, cold)]
    assert volts[0] == pytest.approx(volts[1], rel=1e-12) and volts[0] < volts[2] - 1e-6
    for case in ("max", "min"):  # the minimum case of IEC 60909 uses the end temperature, once
        currents = [solve(n, case=case)[1]["n2"]["ik_ka"] for n in (warm, cold)]
        assert currents[0] == pytest.approx(currents[1], rel=1e-12)
    classical = {"schema_version": "1.0.0", "id": "c", "method": "classical_no_load", "fault_type": "three_phase", "terminal_ids": ["n2"], "voltage_pu": 1}
    for case, same_as in (("max", cold), ("min", by_hand)):
        found = [run_short_circuit(n, classical | {"case": case})[0]["faults"][0]["ik_ka"] for n in (warm, same_as)]
        assert found[0] == pytest.approx(found[1], rel=1e-12)


def test_operating_temperature_comes_from_a_cable_type():
    model, _ = iec_plant("max")
    row = model["lines"][0]
    model["types"]["cable"] = [{"id": "K", "name": "K", "operating_temperature_celsius": 90} | {k: row.pop(k) for k in ("r_ohm_per_km", "x_ohm_per_km")}]
    row.update(model="type", type_id="K", type_kind="cable")
    assert validate_network_v1(model) == []
    assert with_tolerance(model, 1)["lines"][0]["r_ohm_per_km"] == pytest.approx(0.16 * 1.28)
    assert with_tolerance(model, -1)["lines"][0]["r_ohm_per_km"] == pytest.approx(0.16)
