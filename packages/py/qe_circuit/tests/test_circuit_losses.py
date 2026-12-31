"""Losses and temperature (WP-6.32) against sums done by hand."""
import json
import math

import numpy as np
import pytest
from circuit_models import damaged, mixed
from qe_circuit.circuit import losses as L
from qe_core.simulation import validate_result
from test_circuit_mixed import G, V, part

F, D, I0, VIN = 2e4, 0.3, 10.0, 200.0
TABLE = [[0, 0], [10, 1e-3], [20, 3e-3]]


def leg(**switch):
    """A chopper into a stiff current: every number follows by hand."""
    return mixed([V(dc=VIN), part("p", "pwm", frequency=F), part("d", "constant", value=D),
                  part("S", "transistor_switch", on_resistance=0.05, forward_voltage=0.8, on_energy=TABLE, off_energy=TABLE, reference_voltage=400, **switch),
                  part("D", "ideal_diode", on_resistance=0.02, forward_voltage=1.1, off_energy=[[0, 2e-4]], reference_voltage=400),
                  part("I", "current_source", dc=I0), G], [("d", "p.duty"), ("p.gate", "S.gate")], ["V.p S.p", "S.n D.n I.p", "V.n D.p I.n g.t"], "S.i", stop_s=20 / F)


def by_hand(rise=0.0, tj=25.0):
    on = D * (0.8 * I0 + 0.05 * (1 + rise * (tj - 25)) * I0**2)
    # Both edges at 10 A. Before and after a change the switch blocks 200 V and the voltage of the diode.
    return on, 2 * 1e-3 * (VIN + 1.1 + 0.02 * I0) / 400 * F


def both(r):
    by = {x["element"]: x for x in r["values"]["switches"]}
    return by["S"], by["D"]


def study(m, *window, **k):
    r = L.losses(m, *window, **k)
    assert not validate_result(r), validate_result(r)
    json.dumps(r, allow_nan=False)
    return r


def test_losses_of_a_chopper_into_a_stiff_current():
    r = study(leg(), 10 / F, 20 / F)
    assert r["status"] == "complete" and not r["diagnostics"], r["diagnostics"]
    s, d = both(r)
    on, edges = by_hand()
    assert s["forward_w"] + s["resistance_w"] == pytest.approx(on, rel=1e-6)
    assert s["on_w"] + s["off_w"] == pytest.approx(edges, rel=1e-6) and s["rms_a"] == pytest.approx(I0 * math.sqrt(D), rel=1e-6)
    assert d["forward_w"] + d["resistance_w"] == pytest.approx((1 - D) * (1.1 * I0 + 0.02 * I0**2), rel=1e-6)
    b = r["values"]["balance"]
    assert abs(b["unexplained_w"]) < 1e-6 * b["given_w"] and b["given_w"] == pytest.approx(VIN * D * I0, rel=1e-5)
    load = D * (VIN - 0.8 - 0.5) * I0 - (1 - D) * (1.1 + 0.2) * I0
    assert b["taken_w"] == pytest.approx(load, rel=1e-5) and b["efficiency"] == pytest.approx(load / (VIN * D * I0 + edges + d["off_w"]), rel=1e-5)


def test_window_that_cuts_steps():
    """Any whole number of periods gives the same means, wherever it begins."""
    a = both(study(leg(), 10 / F, 20 / F))[0]["total_w"]
    assert both(study(leg(), 10.137 / F, 13.137 / F))[0]["total_w"] == pytest.approx(a, rel=1e-6)


def test_junction_temperature_and_sink():
    rise = 5e-3
    cooling = {"S": {"stages": [[0.2, 1e-3], [0.4, 0.05]], "to_sink": 0.1, "limit": 125.0}, "D": {"stages": [[1.0, 0.01]], "limit": 125.0}}
    r = study(leg(resistance_rise=rise), 10 / F, 20 / F, ambient=40, cooling=cooling, sink=0.5)
    s, d = both(r)
    on, edges = by_hand(rise, s["junction_c"])
    loss = on + edges
    assert s["loss_when_warm_w"] == pytest.approx(loss, rel=1e-6)
    assert s["junction_c"] == pytest.approx(40 + 0.7 * loss + 0.5 * (loss + d["loss_when_warm_w"]), rel=1e-6)
    assert d["junction_c"] == pytest.approx(40 + 1.0 * d["loss_when_warm_w"] + 0.5 * (loss + d["loss_when_warm_w"]), rel=1e-6)
    assert s["junction_c"] < s["peak_junction_c"] < s["junction_c"] + 1
    # On the largest sink exactly one junction is at its limit.
    size = r["values"]["sink"]["largest_k_per_w"]
    r = study(leg(resistance_rise=rise), 10 / F, 20 / F, ambient=40, cooling=cooling)
    assert max(x["junction_c"] for x in r["values"]["switches"]) == pytest.approx(125, abs=1e-6) and r["values"]["sink"]["resistance_k_per_w"] == size
    r = study(leg(resistance_rise=rise), 10 / F, 20 / F, ambient=40, cooling=cooling, sink=2 * size)
    assert {x["code"] for x in r["diagnostics"]} == {"TOO_HOT"}


def test_impossible_cooling():
    def code(sink=None, rise=0.0, **c):
        r = study(leg(resistance_rise=rise), 10 / F, 20 / F, cooling={"S": c}, sink=sink)
        return r["diagnostics"][0]["code"], r["status"]
    assert code(stages=[[5, 0.1]], limit=100) == ("NO_HEATSINK", "failed")
    assert code(stages=[[0.1, 0.1]], rise=0.05, sink=30.0) == ("THERMAL_RUNAWAY", "failed")
    assert code(stages=[[0.1, 0.1, 3]]) == ("THERMAL_STAGES", "failed") and code(stages=[[0.1, -1]]) == ("THERMAL_STAGES", "failed")
    assert code(limit="hot") == ("THERMAL_VALUE", "failed") and code(sink=-1) == ("THERMAL_VALUE", "failed")


@pytest.mark.parametrize("window, code", [((5e-4, 5e-4), "WINDOW"), ((0, 1), "WINDOW"), ((float("nan"), 1e-3), "THERMAL_VALUE")])
def test_impossible_window(window, code):
    r = L.losses(leg(), *window)
    assert (r["status"], r["diagnostics"][0]["code"]) == ("failed", code)


def test_unknown_switch_no_switch_and_bad_table():
    assert L.losses(leg(), 0, 1e-4, cooling={"Q": {}})["diagnostics"][0]["code"] == "MISSING_LINK"
    m = mixed([V(dc=1), part("R", "resistor", resistance=1), G], [], ["V.p R.p", "V.n R.n g.t"], "R.i")
    assert L.losses(m, 0, 1e-4)["diagnostics"][0]["code"] == "NO_SWITCHES"
    m = leg()
    next(e for e in m["systems"][0]["elements"] if e["id"] == "S")["parameters"]["on_energy"] = [[5, 1], [1, 2]]
    r = L.losses(m, 0, 1e-3)
    assert r["status"] == "failed" and r["diagnostics"][0]["element_ref"]["field"] == "on_energy"


def test_table_beyond_its_last_row():
    assert L.read(np.array(TABLE), 30.0) == (pytest.approx(5e-3), True) and L.read(np.array(TABLE), -15.0) == (pytest.approx(2e-3), False)
    m = leg()
    next(e for e in m["systems"][0]["elements"] if e["id"] == "S")["parameters"]["on_energy"] = [[0, 0], [5, 1e-4]]
    r = study(m, 10 / F, 20 / F)
    assert [d["code"] for d in r["diagnostics"]] == ["TABLE_RANGE"] and both(r)[0]["on_w"] == pytest.approx(2e-4 * 201.3 / 400 * F, rel=1e-6)


def test_course_of_temperature_that_repeats():
    """Half a period on, half off. For one stage the highest value is known: R P (1 - e^-a) / (1 - e^-2a) with a = T / (2 tau)."""
    n, tau, r, p, period = 400, 0.03, 0.8, 50.0, 0.02
    course = np.where(np.arange(n) < n / 2, p, 0.0)
    a = period / 2 / tau
    assert L.repeated([[r, tau]], period / n, course).max() == pytest.approx(r * p * (1 - math.exp(-a)) / (1 - math.exp(-2 * a)), rel=1e-12)
    assert L.step_response([[r, tau], [0.1, 0]], [0, tau, 1e9], p) == pytest.approx([5, 5 + 40 * (1 - math.exp(-1)), 45])


def test_energy_of_an_inverter_with_a_motor_like_load():
    """What the source gives = what the resistors take + what the coils store + conduction, over half a period of the current."""
    from test_circuit_converters import three_phase
    m = three_phase("inverter_sine", 0.8, stop_s=0.01)
    r = study(m, 2e-3, 9e-3)
    assert r["status"] == "complete", r["diagnostics"]
    b = r["values"]["balance"]
    assert abs(b["unexplained_w"]) < 2e-3 * b["given_w"] and abs(b["stored_w"]) > 1e-3 * b["given_w"]


def test_no_damage_to_the_cooling_ends_in_an_exception():
    m = leg()
    m["solver"]["stop_s"] = 2 / F
    for path, bad, cooling in damaged({"S": {"stages": [[0.2, 1e-3]], "to_sink": 0.1, "limit": 125.0}}):
        r = L.losses(m, 1 / F, 2 / F, cooling=cooling)
        assert validate_result(r) == [] and (r["status"] == "complete" or r["diagnostics"]), (path, bad)
        json.dumps(r, allow_nan=False)
