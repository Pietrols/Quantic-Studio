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
                  part("D", "ideal_diode", on_resistance=0.02, forward_voltage=1.1, on_energy=[[0, 0]], off_energy=[[0, 2e-4]], reference_voltage=400),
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
    loss = on + edges + (1 - D) * (VIN + 1.1 + 0.02 * I0) ** 2 * 1e-9          # the last term is the leakage
    assert s["loss_when_warm_w"] == pytest.approx(loss, rel=1e-6)
    assert s["junction_c"] == pytest.approx(40 + 0.7 * loss + 0.5 * (loss + d["loss_when_warm_w"]), rel=1e-6)
    assert d["junction_c"] == pytest.approx(40 + 1.0 * d["loss_when_warm_w"] + 0.5 * (loss + d["loss_when_warm_w"]), rel=1e-6)
    assert s["junction_c"] < s["peak_junction_c"] < s["junction_c"] + 1
    # On the largest sink exactly one junction is at its limit.
    size = r["values"]["sink"]["largest_k_per_w"]
    r = study(leg(resistance_rise=rise), 10 / F, 20 / F, ambient=40, cooling=cooling)
    assert max(x["peak_junction_c"] for x in r["values"]["switches"]) == pytest.approx(125, abs=1e-6) and r["values"]["sink"]["resistance_k_per_w"] == size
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
    course = np.where(np.arange(n) < n / 2, p, 0.0)[:, None] * np.ones(3)
    times = np.linspace(0, period, n + 1)
    a = period / 2 / tau
    assert L.Course([[r, tau]], times, np.stack([course, 0 * course]), np.zeros((2, n))).highest(1.0) == pytest.approx(r * p * (1 - math.exp(-a)) / (1 - math.exp(-2 * a)), rel=1e-12)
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


def discharge(**diode):
    """5 V in a capacitor, a diode and a resistor. No source anywhere."""
    return mixed([part("C", "capacitor", capacitance=1e-6, initial=5.0), part("D", "ideal_diode", forward_voltage=0.0, on_resistance=1.0, **diode), part("R", "resistor", resistance=9.0), G],
                 [], ["C.p D.p", "D.n R.p", "C.n R.n g.t"], "C.v", stop_s=3e-5, relative_tolerance=1e-4)


def test_a_circuit_without_a_source_has_a_balance_too():
    """C V^2 / 2 (1 - e^-2T/RC) leaves the capacitor: a tenth of it heats the diode. There is no efficiency without a source."""
    r = study(discharge(), 0, 2e-5)
    b = r["values"]["balance"]
    left = 12.5e-6 * (1 - math.exp(-4)) / 2e-5
    assert r["status"] == "complete" and b["given_w"] == 0 and b["efficiency"] is None
    assert b["stored_w"] == pytest.approx(-left, rel=1e-2) and b["conduction_w"] == pytest.approx(left / 10, rel=1e-2)
    assert [d["code"] for d in r["diagnostics"] if d["code"] == "BALANCE"] == ([] if abs(b["unexplained_w"]) <= 1e-2 * left else ["BALANCE"])
    lossy = study(discharge(on_energy=[[0, 0]], off_energy=[[0, 1e-6], [1, 1e-6]], reference_voltage=1.0), 0, 3e-5)          # energies of switching are no supply
    assert lossy["values"]["balance"]["efficiency"] is None
    never = mixed([V(dc=0), *[(e["id"], e["type"], e["parameters"]) for e in discharge()["systems"][0]["elements"]]], [], ["V.p C.p D.p", "D.n R.p", "V.n C.n R.n g.t"], "C.v", stop_s=1e-5)
    never["systems"][0]["elements"][1]["parameters"].pop("initial")
    assert study(never, 0, 1e-5)["values"]["balance"]["efficiency"] is None
    rough = discharge()
    rough["solver"] |= {"relative_tolerance": 0.3, "absolute_tolerance": 1.0}
    r = study(rough, 0, 2e-5)          # a poor run gets a share of the energy that moved, whatever it is
    assert r["status"] == "complete" and all("inf" not in d["message"] and "nan" not in d["message"] for d in r["diagnostics"])
    still = study(mixed([part("C", "capacitor", capacitance=1e-6), part("D", "ideal_diode"), part("R", "resistor", resistance=9.0), G], [], ["C.p D.p", "D.n R.p", "C.n R.n g.t"], "C.v", stop_s=1e-5), 0, 1e-5)
    assert still["values"]["balance"]["efficiency"] is None and "BALANCE" not in [d["code"] for d in still["diagnostics"]]


@pytest.mark.parametrize("tau", [0.0, 1e-9, 2e-6])
def test_the_limit_holds_for_the_hottest_moment(tau):
    """43.3 W for 30 percent of the time are 13 W on average. A fast stage of 1 K/W is then (43.3 - 13) K above its mean at the end of a pulse."""
    m = leg()
    for e in m["systems"][0]["elements"]:
        e["parameters"] = {k: v for k, v in e["parameters"].items() if not k.endswith("_energy")} | ({"forward_voltage": 0.0, "on_resistance": 13 / D / I0**2} if e["id"] == "S" else {})
    pulse, mean, on, off = 13 / D, 13.0, D / F, (1 - D) / F
    top = pulse if tau == 0 else pulse * -math.expm1(-on / tau) / -math.expm1(-(on + off) / tau)
    cooling = {"S": {"stages": [[1.0, tau], [0.2, 10.0]], "limit": 90.0}}
    r = study(m, 10 / F, 20 / F, ambient=40, cooling=cooling)
    s = both(r)[0]
    assert s["peak_junction_c"] == pytest.approx(90, abs=1e-3) and s["peak_junction_c"] - s["junction_c"] == pytest.approx(top - mean, rel=1e-3)
    assert "TOO_HOT" not in {d["code"] for d in r["diagnostics"]}
    size = r["values"]["sink"]["largest_k_per_w"]
    hot = study(m, 10 / F, 20 / F, ambient=40, cooling=cooling, sink=size * 1.05)          # the mean stays far below 90 here
    found = [d for d in hot["diagnostics"] if d["code"] == "TOO_HOT"]
    assert both(hot)[0]["junction_c"] < 90 and len(found) == 1 and found[0]["element_ref"]["element_id"] == "main/S"
    refused = study(m, 10 / F, 20 / F, ambient=40, cooling={"S": {"stages": [[1.0, tau], [0.2, 10.0]], "limit": 40 + 1.2 * mean + (top - mean) / 2}})
    assert refused["diagnostics"][0]["code"] == "NO_HEATSINK"


def one_kind(rows, times, power, edges):
    power, edges = np.asarray(power, dtype=float), np.asarray(edges, dtype=float)
    return L.Course(rows, times, np.stack([power, 0 * power]), np.stack([edges, 0 * edges]))


def test_the_energy_of_one_edge_heats_a_stage_at_once():
    """An edge of E joule lifts a stage by R E / tau, however long the steps are."""
    r, tau, e, period = 0.5, 1e-3, 2e-3, 1e-2
    for n in (2, 100):
        got = one_kind([[r, tau]], np.linspace(0, period, n + 1), np.zeros((n, 3)), np.where(np.arange(n) == n // 2, e, 0.0))
        assert got.highest(1.0) == pytest.approx(r * e / tau / -math.expm1(-period / tau), rel=1e-12)
    got = one_kind([[r, 0.0]], np.arange(5.0), [[4.0] * 3, [0] * 3, [0] * 3, [0] * 3], [0, 8.0, 0, 0])
    assert got.at(np.arange(4), np.zeros(4))[0] == pytest.approx([r * 6, r * 2, r * 2, r * 2]) == got.after[0]


@pytest.mark.parametrize("tau", [1e-7, 1e-4, 3e-3, 0.02, 1.0, 1e5, 1e12, 1e308])
def test_temperature_does_not_depend_on_the_steps(tau):
    """Two steps with a power that runs along parabolas against an independent integrator, from stages far faster to far slower than a step."""
    from scipy.integrate import quad
    times, curve = np.array([0.0, 0.004, 0.01]), [[10.0, 22.5, 40.0], [30.0, 7.5, 0.0]]            # 10 (1 + x)^2 and 30 (1 - x)^2
    power = [lambda t: 10 * (1 + t / 0.004) ** 2, lambda t: 30 * (1 - (t - 0.004) / 0.006) ** 2]
    got = one_kind([[2.0, tau]], times, curve, np.zeros(2))

    def exact(t):                # the sum over all that came before; whole periods add up to one factor
        total = 0.0
        for a, b, p in ((0, 0.004, power[0]), (0.004, 0.01, power[1])):
            for shift in (0.0, -0.01):
                top = min(b + shift, t)
                low = max(a + shift, t - 40 * tau, t - 0.01)
                if top > low:
                    total += quad(lambda x, p=p, s=shift: p(x - s) * math.exp(-(t - x) / tau), low, top, epsabs=0, epsrel=1e-11, limit=200)[0]
        return 2.0 / tau * total / -math.expm1(-0.01 / tau)
    for s in (0.05, 0.3, 0.8, 1.0):
        both_steps = got.at(np.array([0, 1]), np.array([s, s]))[0]
        assert both_steps == pytest.approx([exact(0.004 * s), exact(0.004 + 0.006 * s)], rel=1e-7)


def test_a_long_window_does_not_hide_the_peak():
    """The same course, looked at for 10 and for 200 periods, has the same highest temperature."""
    m = leg()
    m["solver"]["stop_s"] = 220 / F
    cooling = {"S": {"stages": [[1.0, 1e-5]]}}
    short, long = (both(study(m, 10 / F, (10 + n) / F, cooling=cooling, sink=0.1))[0] for n in (10, 200))
    assert long["peak_junction_c"] == pytest.approx(short["peak_junction_c"], rel=1e-5) and long["peak_junction_c"] > long["junction_c"] + 10


def test_every_change_without_an_energy_table_is_named():
    """One filled table says nothing about the others: a loss that is left out is unknown, and [[0, 0]] says that there is none."""
    def left_out(**gone):
        m = leg()
        for e in m["systems"][0]["elements"]:
            for name in gone.get(e["id"], []):
                del e["parameters"][name]
        return [d for d in study(m, 10 / F, 20 / F)["diagnostics"] if d["code"] == "NO_ENERGY_TABLE"]
    assert left_out() == []
    (d,) = left_out(S=["off_energy"])
    assert d["element_ref"] == {"element_type": "element", "element_id": "main/S", "field": "off_energy"} and "S: off_energy." in d["message"]
    (d,) = left_out(D=["on_energy", "off_energy"])
    assert "D: " in d["message"] and "on_energy" in d["message"] and "off_energy" in d["message"] and "S: " not in d["message"]
    (d,) = left_out(S=["on_energy"], D=["off_energy"])
    assert "D: off_energy; S: on_energy." in d["message"]


def test_leakage_of_a_blocking_part_is_a_loss():
    """100 V across 1 mS are 10 W, in the table, in the balance and in the junction; the resistance that grows with temperature has no part in it."""
    m = mixed([V(dc=100), part("D", "ideal_diode", off_conductance=1e-3, resistance_rise=5e-3), part("R", "resistor", resistance=1e-6), G], [], ["V.p D.n", "D.p R.p", "V.n R.n g.t"], "D.v", stop_s=1e-3)
    r = study(m, 0, 1e-3, ambient=40, sink=0.5, cooling={"D": {"stages": [[2.0, 1e-4]]}})
    (d,) = r["values"]["switches"]
    assert d["leakage_w"] == pytest.approx(10, rel=1e-6) == d["total_w"] and d["forward_w"] == d["resistance_w"] == 0
    assert d["junction_c"] == pytest.approx(65, rel=1e-6) == d["peak_junction_c"] and d["loss_when_warm_w"] == pytest.approx(10, rel=1e-6)
    assert r["values"]["balance"]["conduction_w"] == pytest.approx(10, rel=1e-6) and "BALANCE" not in {x["code"] for x in r["diagnostics"]}


def test_losses_of_all_switches_are_the_conduction_of_the_balance():
    """Leaky switches in a chopper: what the table says part by part is what the circuit lost in them."""
    r = study(leg(off_conductance=1e-3), 10 / F, 20 / F)
    rows = r["values"]["switches"]
    assert sum(x["forward_w"] + x["resistance_w"] + x["leakage_w"] for x in rows) == pytest.approx(r["values"]["balance"]["conduction_w"], rel=1e-9)
    assert both(r)[0]["leakage_w"] == pytest.approx((1 - D) * 201.3**2 * 1e-3, rel=1e-4)


def test_a_loss_that_falls_with_temperature_settles():
    """1 W that falls by 0.02 W per kelvin at 100 K/W: T = 25 + 100 (1 - 0.02 (T - 25)), so 58.33 degrees and a third of a watt."""
    t = L.temperatures(25.0, np.array([1.0]), np.array([-0.02]), np.array([100.0]), np.zeros((1, 1)))
    assert t == pytest.approx([25 + 100 / 3]) and L.largest_sink(25.0, np.array([1.0]), np.array([-0.02]), np.array([100.0]), np.array([60.0])) > 0
    both_ways = L.temperatures(25.0, np.array([1.0, 1.0]), np.array([-0.5, 0.005]), np.array([50.0, 50.0]), np.full((2, 2), 10.0))
    loop = (np.diag([50.0, 50.0]) + 10) * [-0.5, 0.005]
    assert both_ways == pytest.approx(np.linalg.solve(np.eye(2) - loop, 25 + (np.diag([50.0, 50.0]) + 10) @ (np.array([1.0, 1.0]) - np.array([-0.5, 0.005]) * 25)))
    assert L.temperatures(25.0, np.array([1.0]), np.array([0.0101]), np.array([100.0]), np.zeros((1, 1))) is None


def test_a_resistance_below_zero_is_refused():
    """Minus one percent per kelvin is no resistance any more above 125 degrees."""
    r = L.losses(leg(resistance_rise=-0.01), 10 / F, 20 / F, ambient=150, sink=0.0, cooling={"S": {"limit": 200}})
    assert r["status"] == "failed" and (r["diagnostics"][0]["code"], r["diagnostics"][0]["element_ref"]["element_id"]) == ("RESISTANCE_RISE", "main/S")


def test_the_hottest_instant_is_found_between_all_samples():
    """100 (1 - t)^2 W for a second, again and again, on 1 K/W and 0.1 s: 65.8629 K at 0.1884 s. The stationary point follows from the closed answer."""
    from scipy.optimize import minimize_scalar
    rng = np.random.default_rng(6)
    course = L.Course([[1.0, 0.1]], [0.0, 1.0], np.array([[[100.0, 25.0, 0.0]], [[0.0] * 3]]), np.zeros((2, 1)))
    assert course.highest(1.0) == pytest.approx(65.8629, abs=1e-4)
    for _ in range(60):
        n = int(rng.integers(1, 6))
        rows = [[float(rng.uniform(0.1, 2)), float(10 ** rng.uniform(-6, 2))] for _ in range(int(rng.integers(1, 4)))]
        times, currents = np.append(0.0, np.cumsum(10 ** rng.uniform(-3, 0, n))), rng.uniform(-20, 20, (n, 2))
        i = np.stack([currents[:, 0], currents.mean(axis=1), currents[:, 1]], axis=1)
        course = L.Course(rows, times, np.stack([1.5 * abs(i) if (currents.prod(axis=1) > 0).all() else 0 * i, 0.05 * i * i]), rng.uniform(0, 0.1, (2, n)) * [[1], [0]])
        factor = float(rng.uniform(0.3, 2))

        def f(k, x, course=course, factor=factor):
            return float(np.array([1.0, factor]) @ course.at(np.array([k]), np.array([x]))[:, 0])
        best = -np.inf
        for k in range(n):
            grid = np.unique(np.concatenate([np.linspace(0, 1, 400), np.geomspace(1e-9, 1, 400)]))
            seen = [f(k, x) for x in grid]
            at = int(np.argmax(seen))
            fine = minimize_scalar(lambda x, k=k: -f(k, x), bounds=(grid[max(at - 1, 0)], grid[min(at + 1, len(grid) - 1)]), method="bounded", options={"xatol": 1e-12})
            best = max(best, seen[at], -fine.fun)
        best = max(best, float((np.array([1.0, factor]) @ course.after).max()))
        assert course.highest(factor) == pytest.approx(best, rel=1e-7)
