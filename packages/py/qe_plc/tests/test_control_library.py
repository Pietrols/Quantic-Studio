"""Control library quantic-control 1.0.0 (WP-5.41). Expected values: steps worked by hand, closed solutions, and the difference equation of Astrom and Hagglund (1995), equations 3.38 to 3.40 and Table 3.1."""
import copy
import json
import math
import random

import pytest
from qe_core.automation import validate_project
from qe_plc import run as R
from qe_plc.controller import prepare_task
from qe_plc.library import control
from qe_plc.runtime import Controller
from test_controller_runtime import event, model, program, signals, study
from test_resource import go

INPUTS = {"SP": "LREAL", "PV": "LREAL", "PvOk": "BOOL", "K": "LREAL", "Ti": "TIME", "Td": "TIME", "B": "LREAL", "N": "LREAL", "Low": "LREAL", "High": "LREAL", "Bias": "LREAL", "Direct": "BOOL",
          "Manual": "BOOL", "ManualOut": "LREAL", "Track": "BOOL", "TrackOut": "LREAL", "Tt": "TIME", "Method": "PID_Form"}
OUTPUTS = {"Out": "REAL", "P": "LREAL", "I": "LREAL", "D": "LREAL", "Error": "REAL", "AtLow": "BOOL", "AtHigh": "BOOL", "Held": "BOOL", "BadSettings": "BOOL", "Cycle": "TIME"}
START = {"PvOk": True, "B": 1.0, "N": 10.0, "Low": -1e6, "High": 1e6, "Method": "Backward"}
LIBRARY = control.load()
WRAP = f"C({', '.join(f'{n} := {n}' for n in INPUTS)}); " + " ".join(f"{n} := C.{n};" for n in OUTPUTS)


def units(*more):
    return [program("Loop", WRAP, **{f"In_{n}": t for n, t in INPUTS.items()}, **{f"Out_{n}": t for n, t in OUTPUTS.items()}, C="PID"), *more, *copy.deepcopy(LIBRARY["program_units"])]


def plant(period=1000, **start):
    """One program that only calls the PID. Every input and output is a tag of the same name."""
    tags = {n: {"type": t, "initial": (START | start)[n]} if n in START | start else t for n, t in (INPUTS | OUTPUTS).items()}
    return model(units(), {f"Loop/{n}": n for n in INPUTS | OUTPUTS}, tags, period=period, data_types=copy.deepcopy(LIBRARY["data_types"]))


def drive(rows, period=1000, **start):
    """Inputs of each scan, as far as they change: [{name: value}]. Returns {output: [value after scan 0, 1, ...]}."""
    events = [event(k * period, "t-" + name, value) for k, row in enumerate(rows) for name, value in row.items()]
    result, trace, found = R.run_study(plant(period, **start), study(len(rows) * period, events))
    assert result is not None and result["status"] == "complete", [d.message for d in found]
    seen = signals(trace)

    def after(name):
        """Outputs of scan k count from (k + 1) T."""
        changes, values, at = seen[name], [], 0
        for k in range(len(rows)):
            while at + 1 < len(changes) and changes[at + 1][0] <= (k + 1) * period:
                at += 1
            values.append(changes[at][1])
        return values
    return {name: after(name) for name in OUTPUTS}


def near(found, expected, tolerance=1e-9):
    assert len(found) == len(expected)
    for k, (a, b) in enumerate(zip(found, expected)):
        assert math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance), (k, a, b)


def wanted(seen):
    return [p + i + d for p, i, d in zip(seen["P"], seen["I"], seen["D"])]


# the three discrete forms --------------------------------------------------------------------------
def coefficients(method, k, ti, td, n, h):
    """Table 3.1, p. 99: (bi1, bi2, ad, bd)."""
    return {"Forward": (0, k * h / ti, 1 - n * h / td, k * n),
            "Backward": (k * h / ti, 0, td / (td + n * h), k * td * n / (td + n * h)),
            "Tustin": (k * h / 2 / ti, k * h / 2 / ti, (2 * td - n * h) / (2 * td + n * h), 2 * k * td * n / (2 * td + n * h))}[method]


@pytest.mark.parametrize("method", ["Backward", "Tustin", "Forward"])
def test_each_form_is_the_difference_equation_of_the_book(method):
    chance = random.Random(41)
    for _ in range(8):
        h = chance.choice([0.05, 0.1, 0.5])
        k, ti, td, n, b = chance.uniform(0.1, 5), chance.randint(500, 20000) / 1000, chance.randint(1000, 8000) / 1000, chance.uniform(2, 3.5), chance.choice([0.0, 0.3, 1.0])
        bi1, bi2, ad, bd = coefficients(method, k, ti, td, n, h)
        s = (k + bi1 + bd, -k * (1 + ad) - bi1 * ad + bi2 - 2 * bd, k * ad - bi2 * ad + bd)  # equation 3.40
        t = (k * b + bi1, -k * b * (1 + ad) - bi1 * ad + bi2, k * b * ad - bi2 * ad)
        # Everything is zero for three scans, so that the past in the equation is known.
        r, y = ([0.0] * 3 + [chance.uniform(-5, 5) for _ in range(40)] for _ in "ry")
        u = [0.0] * 3
        for i in range(3, len(r)):
            u.append(sum(t[j] * r[i - j] - s[j] * y[i - j] for j in range(3)) + (1 + ad) * u[i - 1] - ad * u[i - 2])
        seen = drive([{"SP": a, "PV": c} for a, c in zip(r, y)], round(h * 1000), K=k, Ti=round(ti * 1000), Td=round(td * 1000), N=n, B=b, Method=method)
        near(wanted(seen), u, 1e-8)


def test_steps_by_hand_on_an_integrating_process():
    """K = 0.5, Ti = 4 s, a step of 1 each second: y(k+1) = y(k) + u(k). P = 0.5 e, and I grows by 0.5 / 4 e, but not in the first call."""
    seen = drive([{"SP": 1.0, "PV": 0.0}, {"PV": 0.5}, {"PV": 0.8125}, {"PV": 0.9921875}], K=0.5, Ti=4000)
    assert seen["P"] == [0.5, 0.25, 0.09375, 0.00390625] and seen["I"] == [0.0, 0.0625, 0.0859375, 0.0869140625]
    assert seen["Out"] == [0.5, 0.3125, 0.1796875, 0.0908203125] and seen["Error"] == [1.0, 0.5, 0.1875, 0.0078125]  # each one leads to the next PV
    assert seen["Cycle"] == [0, 1000, 1000, 1000] and seen["D"] == [0.0] * 4


def test_the_derivative_by_hand():
    """K = 2, Td = 1 s, N = 4, h = 1 s. Backward: D = D / 5 - 8 / 5 dy. PV rises by 5 once."""
    seen = drive([{"SP": 0.0, "PV": 0.0}, {"PV": 5.0}, {}, {}], K=2.0, Td=1000, N=4.0)
    near(seen["D"], [0.0, -8.0, -1.6, -0.32])
    near(drive([{"SP": 0.0}, {"SP": 5.0}, {}], K=2.0, Td=1000, N=4.0)["D"], [0.0, 0.0, 0.0])  # a step of the setpoint gives no derivative
    # Tustin: D = (2 - 4) / (2 + 4) D - 16 / 6 dy, so it changes its sign: ringing.
    near(drive([{"PV": 0.0}, {"PV": 5.0}, {}, {}], K=2.0, Td=1000, N=4.0, Method="Tustin")["D"], [0.0, -40 / 3, 40 / 9, -40 / 27])


def closed(period, method, seconds):
    """PV of an integrator y' = u in a closed loop, as two programs of one task: the process first, with the output of the scan before."""
    tank = program("Tank", "Y := Y + U * Step; PV := Y;", In_U="LREAL", In_Step="LREAL", Out_PV="LREAL", Y="LREAL")
    wide = program("Wide", "W := Out;", In_Out="REAL", Out_W="LREAL")
    tags = {n: {"type": t, "initial": v} if (v := (START | {"SP": 1.0, "K": 2.0, "Ti": 2000, "Method": method}).get(n)) is not None else t for n, t in (INPUTS | OUTPUTS).items()}
    links = {**{f"Loop/{n}": n for n in INPUTS | OUTPUTS}, "Tank/U": "W", "Tank/Step": "Step", "Tank/PV": "PV", "Wide/Out": "Out", "Wide/W": "W"}
    m = model(units(tank, wide), links, {**tags, "W": "LREAL", "Step": {"type": "LREAL", "initial": period / 1000}}, order=["Tank", "Loop", "Wide"], period=period, data_types=copy.deepcopy(LIBRARY["data_types"]))
    result, trace, _ = R.run_study(m, study(round(seconds * 1000) + period))
    assert result["status"] == "complete"
    return signals(trace)["PV"][-1][1]


@pytest.mark.parametrize("method", ["Backward", "Tustin", "Forward"])
def test_the_closed_loop_goes_to_the_solution_of_the_continuous_one(method):
    """y' = u with K = 2 and Ti = 2 s has a double pole at -1 per second and the error (1 - t) exp(-t). The output stands still between two runs, so the distance is of first order in the period for every form."""
    exact = 1 - (1 - 2) * math.exp(-2)
    off = [abs(closed(period, method, 2) - exact) for period in (40, 20, 10)]
    assert off[2] < 0.01 and all(1.7 < a / b < 2.3 for a, b in zip(off, off[1:]))


@pytest.mark.parametrize("period,settles", [(200, True), (800, True), (850, False)])
def test_a_slow_task_makes_a_good_loop_unstable(period, settles):
    """Backward form on y(k+1) = y(k) + h u(k): z^2 + (h K + h^2 K / Ti - 2) z + 1 - h K = 0. Both roots are inside the circle while 4 - 2 h K - h^2 K / Ti > 0, for K = 2 and Ti = 2 s while h < sqrt(8) - 2 = 0.828 s."""
    assert (period / 1000 < math.sqrt(8) - 2) is settles
    far = abs(closed(period, "Backward", 200 * period / 1000) - 1)
    assert far < 0.01 if settles else far > 100


def test_the_order_of_the_integral_shows_on_a_ramp():
    """e(t) = t from 0 to 4 s, K / Ti = 1 per second: the integral is 8. Backward and forward are off by h / 2 times 4, Tustin is exact."""
    ramp = [{"SP": float(k), "PV": 0.0} for k in range(5)]
    assert [drive(ramp, K=1.0, Ti=1000, B=0.0, Method=m)["I"][-1] for m in ("Backward", "Tustin", "Forward")] == [10.0, 8.0, 6.0]


# limits --------------------------------------------------------------------------------------------
def test_at_a_limit_the_wish_settles_where_the_book_says():
    """Standing error e at the limit: v = limit + K Tt / Ti e (Astrom p. 84). K = 2, Ti = 10 s, Tt = 5 s, e = 3: v = 4 + 3."""
    seen = drive([{"SP": 3.0, "PV": 0.0}] + [{}] * 80, K=2.0, Ti=10000, Tt=5000, Low=0.0, High=4.0)
    assert seen["Out"] == [4.0] * 81 and seen["AtHigh"] == [True] * 81 and not any(seen["AtLow"])
    assert math.isclose(wanted(seen)[-1], 7.0, abs_tol=1e-6)


def test_without_tracking_the_integral_winds_up_and_the_output_comes_back_late():
    rows = [{"SP": 3.0, "PV": 0.0}] + [{}] * 49 + [{"SP": -1.0}] + [{}] * 60
    def back(tt):
        out = drive(rows, K=2.0, Ti=10000, Tt=tt, Low=0.0, High=4.0)["Out"]
        return next(k for k in range(50, len(out)) if out[k] < 4.0) - 50
    # With it the output leaves the limit in the same scan. Without it I has grown by 0.6 for each of 49 s and falls by 0.2: I = 29.4 at the change, and -2 + I < 4 needs I < 6, which is 118 scans away.
    assert back(5000) == 0
    with pytest.raises(StopIteration):
        back(86_400_000)


@pytest.mark.parametrize("td,tt,expected", [(0, 0, 10.0), (2500, 0, 5.0), (0, 4000, 4.0)])
def test_the_tracking_time_without_a_given_one(td, tt, expected):
    """One step from the limit: e = 0 after the first call, so the integral only loses h / Tt times what did not get out."""
    seen = drive([{"SP": 0.0, "PV": 0.0}, {}], K=1.0, Ti=10000, Td=td, Tt=tt, Bias=20.0, Low=0.0, High=10.0)
    near(seen["I"], [20.0, 20.0 - 10.0 / expected])


def test_both_limits_and_both_actions():
    seen = drive([{"PV": 2.0}, {"PV": -2.0}, {"PV": 0.5}], K=1.0, Low=-1.0, High=1.0)
    assert seen["Out"] == [-1.0, 1.0, -0.5] and seen["AtLow"] == [True, False, False] and seen["AtHigh"] == [False, True, False]
    assert drive([{"PV": 2.0}, {"PV": -2.0}, {"PV": 0.5}], K=1.0, Low=-1.0, High=1.0, Direct=True)["Out"] == [1.0, -1.0, 0.5]


# changes of mode and settings ------------------------------------------------------------------------
def test_from_automatic_to_manual_and_back_without_a_bump():
    seen = drive([{"SP": 5.0, "PV": 3.0}, {}, {"Manual": True, "ManualOut": 40.0}, {"PV": 4.0}, {"Manual": False}, {}], K=2.0, Ti=10000, Td=1000)
    # In automatic only the integral moves on, by K h / Ti e = 0.2 in each scan, and the derivative dies away.
    assert seen["Out"][2:4] == [40.0, 40.0]
    assert math.isclose(wanted(seen)[4], 40.0 + 0.2 + seen["D"][4] - seen["D"][3], abs_tol=1e-9)
    assert math.isclose(wanted(seen)[5] - wanted(seen)[4], 0.2 + seen["D"][5] - seen["D"][4], abs_tol=1e-9)
    assert drive([{"Manual": True, "ManualOut": 40.0}], K=1.0, Ti=1000, High=30.0)["Out"] == [30.0]  # manual stops at the limits too


@pytest.mark.parametrize("change", [{"K": 5.0}, {"B": 0.0}, {"Ti": 2000}, {"Td": 4000}, {"N": 3.0}, {"Tt": 77}, {"Method": "Tustin"}, {"Direct": True}, {"K": 0.5, "B": 0.2, "Ti": 90000}])
def test_a_new_setting_gives_no_bump_when_nothing_else_moves(change):
    """Signals at rest and no error: every setting may change and the output stays (Astrom, equation 3.41)."""
    seen = drive([{"SP": 5.0, "PV": 3.0}, {"PV": 4.0}, *[{}] * 3, {"PV": 5.0}, *[{}] * 60, change, {}, {}], K=2.0, Ti=10000, Td=500, B=0.6)
    near(seen["Out"][-4:], [seen["Out"][-4]] * 4, 1e-6)
    assert abs(seen["Out"][-1]) > 0.1


def test_a_bad_value_holds_the_output_and_a_good_one_goes_on_from_there():
    seen = drive([{"SP": 5.0, "PV": 3.0}, {}, {"PvOk": False, "PV": -999.0}, {}, {"PvOk": True, "PV": 3.5}, {}], K=2.0, Ti=10000, Td=1000)
    held = wanted(seen)[1]
    assert seen["Held"] == [False, False, True, True, False, False] and seen["Out"][1] == seen["Out"][2] == seen["Out"][3]
    near([wanted(seen)[4], wanted(seen)[5]], [held, held + 2.0 / 10 * 1.5])  # no jump and no derivative from the gap, then one step of the integral
    assert drive([{"PvOk": False, "Manual": True, "ManualOut": 7.0}, {"ManualOut": 8.0}], K=1.0)["Out"] == [7.0, 8.0]  # a person can go on
    assert drive([{"SP": 9.0, "PvOk": False}, {"PvOk": True}], K=1.0, Bias=4.0, Ti=1000)["Out"] == [0.0, 13.0]  # bad from the start: nothing to hold yet, then the normal start


def test_the_bias_and_a_controller_without_integral():
    assert drive([{"SP": 5.0, "PV": 3.0}, {}, {"Bias": 11.0}], K=2.0, Bias=10.0)["Out"] == [14.0, 14.0, 15.0]


@pytest.mark.parametrize("weight", [0.0, 0.3, 1.0])
def test_the_start_does_not_depend_on_the_weight_of_the_setpoint(weight):
    """Level at its setpoint and the valve at 40: nothing may move. With an error of 2 the output starts at K e + Bias = 44."""
    assert drive([{}, {}, {}], K=2.0, Ti=8000, Bias=40.0, SP=10.0, PV=10.0, B=weight)["Out"] == [40.0] * 3
    assert drive([{}], K=2.0, Ti=8000, Bias=40.0, SP=10.0, PV=8.0, B=weight)["Out"] == [44.0]


def test_a_tracking_input_pulls_the_integral_to_what_really_got_out():
    """No error, output 10, outside only 4 got out: the integral closes the gap with Tt = 4 s, 1 / 4 of it in each second."""
    seen = drive([{"Bias": 10.0, "Track": True, "TrackOut": 4.0}, {}, {}, {"Track": False}, {}], K=1.0, Ti=8000, Tt=4000)
    near(seen["I"], [10.0, 8.5, 7.375, 6.53125, 6.53125])


@pytest.mark.parametrize("wrong", [{"K": -1.0}, {"Ti": -1}, {"Td": -1}, {"Tt": -1}, {"Low": 2e6}, {"Low": 5.0, "High": 5.0}, {"Td": 1000, "N": 0.0}, {"Method": "Forward", "Td": 1000, "N": 2.0}])
def test_settings_that_make_no_sense_hold_the_output_and_say_so(wrong):
    good = {"K": 1.0, "Ti": 5000, "Td": 0, "Tt": 0, "Low": -1e6, "High": 1e6, "N": 10.0, "Method": "Backward"}
    seen = drive([{"SP": 2.0}, {}, wrong, {}, {name: good[name] for name in wrong}, {}], K=1.0, Ti=5000)
    assert seen["BadSettings"] == [False, False, True, True, False, False] and seen["Out"][1] == seen["Out"][2] == seen["Out"][3]
    near(wanted(seen)[4:], [wanted(seen)[1], wanted(seen)[1] + 0.4])
    assert drive([{"Method": "Forward", "Td": 1000, "N": 1.999}, {}])["BadSettings"] == [False, False]


# time ------------------------------------------------------------------------------------------------
def test_uneven_times_between_the_calls_are_measured():
    """Called only in some scans: the integral of a standing error is K / Ti e t, whatever the steps, and D falls by Td / (Td + N h) for each step of its own length."""
    text = f"IF Go THEN {WRAP} END_IF;"
    m = plant(100, K=2.0, Ti=8000, Td=1000, N=1.0, SP=4.0)
    loop = m["program_units"][0]
    loop["body"]["text"] = text
    loop["variables"].append({"id": "Loop/Go", "name": "Go", "section": "input", "type": "BOOL"})
    calls = [0, 1, 2, 5, 6, 13, 40, 41]
    events = [event(k * 100, "Loop_go", k in calls) for k in range(50)]
    for e in events:
        e["target_id"], e["port"] = "i-Loop", "Loop/Go"
    result, trace, found = R.run_study(m, study(5000, sorted([*events, event(200, "t-PV", 1.0)], key=lambda e: e["time_ms"])))
    assert result["status"] == "complete"
    seen = signals(trace)
    d = -2.0 * 1.0 * 1.0 / (1.0 + 0.1)  # the step of PV at the call at 200 ms, 100 ms after the one before
    for a, b in ((2, 5), (5, 6), (6, 13), (13, 40), (40, 41)):
        d *= 1.0 / (1.0 + (b - a) / 10)
    assert math.isclose(seen["D"][-1][1], d, rel_tol=1e-9)
    assert math.isclose(seen["I"][-1][1], 2.0 / 8 * (4.0 * 0.1 + 3.0 * 4.0), rel_tol=1e-9)
    assert [value for _, value in seen["Cycle"]] == [0, 100, 300, 100, 700, 2700, 100]


def test_a_second_call_in_the_same_scan_changes_nothing():
    rows = [{"SP": 3.0, "PV": 1.0}, {"PV": 2.0}, {}, {"PV": 1.5}]
    once = drive(rows, K=2.0, Ti=3000, Td=700, High=3.0)
    global WRAP
    before, WRAP = WRAP, WRAP + " " + WRAP
    try:
        twice = drive(rows, K=2.0, Ti=3000, Td=700, High=3.0)
    finally:
        WRAP = before
    assert twice["Cycle"] == [0] * 4
    for name in ("Out", "P", "I", "D"):
        near(twice[name], once[name])


def test_after_a_restart_it_starts_like_the_first_time():
    m = plant(1000, K=1.0, Ti=10000, SP=5.0, Bias=2.0)
    _, seen, _, _ = go(m, {"id": "s", "name": "S", "kind": "resource", "resource_id": "r1", "duration_ms": 7000, "detail_from_ms": 0, "events": [], "costs": [], "restarts": [{"time_ms": 2500, "off_ms": 500, "mode": "warm"}]})
    # Runs at 0, 1000 and 2000 ms, and again at 3000 ms as the first one: the integral starts from the bias and grows by 0.1 * 5 from the second run on.
    assert [v for _, v in seen["I"]][:4] == [2.0, 2.5, 3.0, 0.0] and seen["I"][4:] == [[3000, 2.0], [4000, 2.5], [5000, 3.0], [6000, 3.5]]


def test_a_task_that_others_delay_measures_its_real_starts():
    """The loop runs every 100 ms, and at 0, 300, 600 ... ms a task of 40 ms goes first. So its runs start at 40, 100, 200, 340 ... ms, and the integral of a standing error follows the time and not the number of runs."""
    m = plant(100, K=1.0, Ti=10000, SP=5.0)
    resource = m["controllers"][0]["resources"][0]
    m["program_units"].append(program("Other", "X := X + 1;", X="INT"))
    resource["tasks"] = [resource["tasks"][0] | {"priority": 5}, {"id": "k2", "name": "First", "kind": "cyclic", "period_ms": 300, "priority": 1}]
    resource["program_instances"].append({"id": "i-Other", "name": "Other_1", "unit_id": "Other", "task_id": "k2", "connections": []})
    result, seen, _, _ = go(m, {"id": "s", "name": "S", "kind": "resource", "resource_id": "r1", "duration_ms": 1000, "detail_from_ms": 0, "events": [], "costs": [{"task_id": "k2", "run_us": 40000, "statement_ns": 0}]})
    starts = [40, 100, 200, 340, 400, 500, 640, 700, 800, 940]
    assert [row[2] for row in result["schedule"]["rows"] if row[0] == 0] == starts
    near([v for _, v in seen["I"]][1:], [0.5 * (t - 40) / 1000 for t in starts[1:]])


def test_a_checkpoint_in_the_middle_goes_on_with_the_same_values():
    chance = random.Random(5)
    events = [event(k * 100, "t-" + name, chance.uniform(-3, 3)) for k in range(12) for name in ("SP", "PV")] + [event(700, "t-Manual", True), event(900, "t-Manual", False)]
    prepared = prepare_task(plant(100, K=2.0, Ti=700, Td=300, Low=-4.0, High=4.0, ManualOut=1.0), study(1200, sorted(events, key=lambda e: e["time_ms"])), {}).value["run"]
    whole, rows = Controller(prepared), []
    for _ in range(12):
        whole.cycle()
        rows.append(copy.deepcopy(whole.tags))
    for cut in range(1, 12):
        first = Controller(prepared)
        for _ in range(cut):
            first.cycle()
        again = Controller.resume(prepared, json.loads(json.dumps(first.checkpoint())))
        for k in range(cut, 12):
            again.cycle()
            assert again.tags == rows[k]


# ratio -----------------------------------------------------------------------------------------------
def test_the_ratio_station():
    names = ({"Wild": "LREAL", "WildOk": "BOOL", "Factor": "LREAL", "Offset": "LREAL", "Low": "LREAL", "High": "LREAL"}, {"Out": "REAL", "AtLow": "BOOL", "AtHigh": "BOOL", "Held": "BOOL", "BadSettings": "BOOL"})
    text = f"R({', '.join(f'{n} := {n}' for n in names[0])}); " + " ".join(f"{n} := R.{n};" for n in names[1])
    loop = program("Loop", text, **{f"In_{n}": t for n, t in names[0].items()}, **{f"Out_{n}": t for n, t in names[1].items()}, R="RATIO")
    start = {"WildOk": True, "Factor": 0.5, "Offset": 1.0, "Low": 2.0, "High": 8.0}
    m = model([loop, *copy.deepcopy(LIBRARY["program_units"])], {f"Loop/{n}": n for n in names[0] | names[1]}, {n: {"type": t, "initial": start[n]} if n in start else t for n, t in (names[0] | names[1]).items()}, data_types=copy.deepcopy(LIBRARY["data_types"]))
    _, trace, _ = R.run_study(m, study(700, [event(0, "t-Wild", 6.0), event(100, "t-Wild", 20.0), event(200, "t-Wild", 1.0), event(300, "t-WildOk", False), event(300, "t-Wild", 6.0), event(400, "t-WildOk", True), event(500, "t-High", 1.0), event(600, "t-Wild", 9.0)]))
    seen = signals(trace)
    assert seen["Out"] == [[0, 0.0], [100, 4.0], [200, 8.0], [300, 2.0], [500, 4.0]]  # 6 / 2 + 1, then the limits, then held, then again 4
    assert seen["Held"] == [[0, False], [400, True], [500, False]] and seen["BadSettings"] == [[0, False], [600, True]] and seen["AtHigh"][:3] == [[0, False], [200, True], [300, False]]


# the library itself ----------------------------------------------------------------------------------
def test_the_library_is_a_valid_part_of_a_project_and_a_changed_copy_is_named():
    m = plant()
    assert validate_project(m) == [] and control.changed(m) == []
    found = R.check_document({"schema_version": "1.0.0", "model": m, "studies": []})
    assert found == []
    pid = next(u for u in m["program_units"] if u["name"] == "PID")
    pid["body"]["text"] = pid["body"]["text"].replace("MIN(1.0", "MIN(0.5")
    (only,) = [d for d in R.check_document({"schema_version": "1.0.0", "model": m, "studies": []}) if d.code == "LIBRARY_CHANGED"]
    assert only.severity == "warning" and only.element_ref == {"element_type": "program_units", "element_id": pid["id"], "field": "body"}
    pid["name"] = "MyPid"
    assert control.changed(m) == []
    assert control.load() is not control.load()  # nobody can change the library for others
