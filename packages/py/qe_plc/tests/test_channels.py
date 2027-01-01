"""Analog channels (WP-5.14). Lines, limits and times are worked by hand; the filter is compared with its closed formula."""
import copy
import json
import math
import random
from pathlib import Path

import pytest
from qe_plc import run as R
from qe_plc.channels import Input
from qe_plc.controller import prepare_task
from qe_plc.ir.machine import DamagedState
from qe_plc.runtime import Controller
from qe_plc.values import round32
from test_controller_runtime import event, model, program, refused, signals, study
from test_debug import Session
from test_resource import ask, cpu, go

LINE = {"raw_low": 0, "raw_high": 20000, "low": 0, "high": 100, "unit": "m"}
READ = program("Read", "Copy := X; Seen := Ok;", In_X="REAL", In_Ok="BOOL", Out_Copy="REAL", Out_Seen="BOOL")
LINKS = {"Read/X": "Level", "Read/Ok": "LevelOk", "Read/Copy": "Copy", "Read/Seen": "Seen"}
TAGS = {"Level": {"type": "REAL", "unit": "m"}, "LevelOk": "BOOL", "Copy": "REAL", "Seen": "BOOL"}


def channel(**parts):
    return {"id": "ai", "name": "LT101", "direction": "input", "signal": "analog", "tag_id": "t-Level", "quality_tag_id": "t-LevelOk", "scaling": LINE, **parts}


def card(m, *channels):
    m["schema_version"] = "1.1.0"
    m["controllers"][0]["io_modules"] = [{"id": "card", "name": "Card", "channels": [{k: v for k, v in c.items() if v is not None} for c in channels]}]
    return m


def plant(*channels, period=100, **tags):
    return card(model([READ], LINKS, {**TAGS, **tags}, period=period), *channels)


def raw(time, value, port=None):
    return event(time, "ai", value, **({"port": port} if port else {}))


def run(m, *events, duration=1000):
    result, trace, found = R.run_study(m, study(duration, sorted(events, key=lambda e: e["time_ms"])))
    assert result is not None, [d.message for d in found]
    json.dumps([result, trace], allow_nan=False)
    return result, signals(trace), [d.code for d in found]


def once(value, **parts):
    """(value of the tag, quality tag, quality) in the first scan, with this raw value from the start."""
    result, seen, _ = run(plant(channel(**parts)), raw(0, value), duration=100)
    return seen["Level"][0][1], seen["LevelOk"][0][1], result["channels"][0]["quality"]


# the line --------------------------------------------------------------------------------------
@pytest.mark.parametrize("value,expected", [(0, 0.0), (20000, 100.0), (10000, 50.0), (5000, 25.0), (-1000, -5.0), (22000, 110.0), (1, 0.005)])
def test_a_straight_line_that_goes_on_beyond_its_points(value, expected):
    assert once(value) == (round32(expected), True, "GOOD")


def test_a_falling_line_and_points_that_are_no_round_numbers():
    falling = {"raw_low": 4, "raw_high": 20, "low": 300, "high": -20, "unit": "m"}  # 320 down over 16: 20 for each step of 1
    assert [once(v, scaling=falling)[0] for v in (4, 20, 12, 5, 3.6)] == [300.0, -20.0, 140.0, 280.0, 308.0]
    odd = {"raw_low": 0.1, "raw_high": 0.7, "low": 0.3, "high": 1.1, "unit": "m"}
    assert [once(v, scaling=odd)[0] for v in (0.1, 0.7)] == [round32(0.3), round32(1.1)]  # the two points exactly, whatever the rounding between them


def test_a_value_in_engineering_units_becomes_the_raw_value_of_the_line():
    result, seen, _ = run(plant(channel()), raw(0, 75.0, "value"), raw(300, 25, "value"))
    assert seen["LT101 raw"] == [[0, 15000.0], [300, 5000.0]] and seen["Level"] == [[0, 75.0], [300, 25.0]]


# limits and answers ----------------------------------------------------------------------------
def test_a_limit_itself_is_good_and_the_next_value_is_bad():
    limits = {"under": 100, "over": 19000, "answer": "last"}
    assert [once(v, limits=limits)[2] for v in (100, 99.999, 19000, 19000.001)] == ["GOOD", "UNDER", "GOOD", "OVER"]
    assert once(-5, limits={"over": 19000, "answer": "last"})[2] == once(1e9, limits={"under": 0, "answer": "last"})[2] == "GOOD"  # a side without a limit is not checked


@pytest.mark.parametrize("answer,expected", [("last", 50.0), ("low", 0.0), ("high", 100.0), ("value", -7.5)])
def test_the_four_answers_to_a_bad_value(answer, expected):
    limits = {"under": 1000, "answer": answer, **({"value": -7.5} if answer == "value" else {})}
    result, seen, _ = run(plant(channel(limits=limits)), raw(0, 10000), raw(250, 0), raw(550, 8000))
    assert seen["Level"] == ([[0, 50.0], [600, 40.0]] if answer == "last" else [[0, 50.0], [300, expected], [600, 40.0]])
    assert seen["LevelOk"] == [[0, True], [300, False], [600, True]] and seen["LT101 quality"] == [[0, "GOOD"], [300, "UNDER"], [600, "GOOD"]]
    row = result["channels"][0]
    assert (row["bad_ms"], row["first_bad_ms"], row["reasons"], row["raw"], row["value"], row["updated_ms"]) == (300, 300, {"UNDER": 300}, 8000.0, 40.0, 900)


def test_without_any_value_the_tag_keeps_its_start_value():
    m = plant(channel(limits={"under": 1, "answer": "high"}), Level={"type": "REAL", "unit": "m", "initial": 12.5})
    result, seen, _ = run(m, raw(450, 10000))
    assert seen["Level"] == [[0, 12.5], [500, 50.0]] and seen["LT101 quality"] == [[0, "NO_VALUE"], [500, "GOOD"]] and seen["LT101 raw"] == [[0, None], [450, 10000.0]]
    assert result["channels"][0]["reasons"] == {"NO_VALUE": 500}
    # Bad from the start with the answer `last`: there is no good value yet.
    assert run(plant(channel(limits={"under": 1, "answer": "last"}), Level={"type": "REAL", "unit": "m", "initial": 12.5}), raw(0, 0))[1]["Level"] == [[0, 12.5]]


def test_a_value_that_the_tag_cannot_hold_is_bad():
    assert once(1e45)[1:] == (False, "RANGE") and once(1e300, scaling={**LINE, "high": 1e30})[1:] == (False, "RANGE")


# filter ----------------------------------------------------------------------------------------
def test_the_filter_closes_the_gap_by_e_in_each_time_constant():
    _, seen, _ = run(plant(channel(filter_ms=200)), raw(0, 0), raw(100, 20000), duration=1000)
    level = dict(map(tuple, seen["Level"]))
    assert level[100 + 200] == round32(100 * (1 - math.exp(-1))) and level[100 + 400] == round32(100 * (1 - math.exp(-2))) and level[0] == 0.0 and 100 not in level
    assert abs(level[300] - 63.212) < 1e-3 and abs(level[500] - 86.466) < 1e-3  # 1 - 1/e and 1 - 1/e^2


def test_what_the_filter_gives_does_not_depend_on_how_often_one_looks():
    rng = random.Random(514)
    steps = [(0, 4000.0)] + [(t, float(rng.randint(0, 20000))) for t in sorted(rng.sample(range(1, 3000), 12))]

    def exact(now):
        y = x = None
        since = 0
        for at, value in (s for s in steps if s[0] <= now):
            y = value / 200 if y is None else x + (y - x) * math.exp(-(at - since) / 350)
            x, since = value / 200, at
        return x + (y - x) * math.exp(-(now - since) / 350)
    for period in (1, 7, 100, 250):
        _, seen, _ = run(plant(channel(filter_ms=350), period=period), *(raw(t, v) for t, v in steps), duration=3000)
        for at, value in seen["Level"]:
            assert value == pytest.approx(exact(at), rel=1e-6, abs=1e-6)


def test_after_a_bad_value_the_filter_starts_again_at_the_first_good_one():
    limits = {"over": 20000, "answer": "last"}
    _, seen, _ = run(plant(channel(filter_ms=1000, limits=limits)), raw(0, 0), raw(200, 30000), raw(400, 16000), raw(500, 4000))
    level = dict(map(tuple, seen["Level"]))
    assert level[400] == 80.0 and 500 not in level and level[600] == round32(20 + 60 * math.exp(-0.1))


# deadband --------------------------------------------------------------------------------------
def test_a_change_of_the_deadband_passes_and_a_smaller_one_does_not():
    # 0.5 m is 100 raw. 50 m passes; +0.495 no; +0.5 yes; then -0.495 from there no; -0.5 yes.
    _, seen, _ = run(plant(channel(deadband=0.5)), raw(0, 10000), raw(100, 10099), raw(200, 10100), raw(300, 10001), raw(400, 10000), raw(500, 10000.5))
    assert seen["Level"] == [[0, 50.0], [200, 50.5], [400, 50.0]]


def test_small_steps_add_up_until_they_pass():
    _, seen, _ = run(plant(channel(deadband=1)), *(raw(100 * k, 10000 + 60 * k) for k in range(10)))  # 0.3 m in each scan
    assert [t for t, _ in seen["Level"]] == [0, 400, 800]


def test_after_a_bad_value_the_first_good_one_passes_whatever_the_deadband():
    _, seen, _ = run(plant(channel(deadband=5, limits={"under": 100, "answer": "last"})), raw(0, 10000), raw(200, 0), raw(300, 10200))
    assert seen["Level"] == [[0, 50.0], [300, 51.0]]


# stale -----------------------------------------------------------------------------------------
def test_a_value_is_stale_to_the_millisecond():
    for stop, period, first in ((150, 10, 350), (151, 10, 360), (149, 10, 350)):
        result, seen, _ = run(plant(channel(stale_after_ms=200), period=period), raw(0, 10000), raw(stop, False, "updates"))
        assert seen["LT101 quality"] == [[0, "GOOD"], [first, "STALE"]] and result["channels"][0]["updated_ms"] == stop


def test_a_broken_connection_hides_what_happens_outside():
    m = plant(channel(stale_after_ms=300, limits={"answer": "high", "over": 19999}))
    _, seen, _ = run(m, raw(0, 10000), raw(100, False, "updates"), raw(200, 4000), raw(700, True, "updates"))
    assert seen["Level"] == [[0, 50.0], [400, 100.0], [700, 20.0]] and seen["LevelOk"] == [[0, True], [400, False], [700, True]]
    # Without a time nobody notices. The value stands still and is called good: the user did not ask for the check.
    _, seen, _ = run(plant(channel()), raw(0, 10000), raw(100, False, "updates"), raw(200, 4000))
    assert seen["Level"] == [[0, 50.0]] and seen["LevelOk"] == [[0, True]] and seen["LT101 raw"] == [[0, 10000.0], [200, 4000.0]]


def test_a_short_break_goes_on_in_the_filter_and_a_long_one_starts_it_again():
    parts = {"filter_ms": 1000, "stale_after_ms": 300}
    for back, expected in ((300, 50 * math.exp(-0.1)), (400, 0.0)):
        _, seen, _ = run(plant(channel(**parts)), raw(0, 10000), raw(100, False, "updates"), raw(150, 0), raw(back, True, "updates"))
        assert dict(map(tuple, seen["Level"]))[back + (100 if expected else 0)] == round32(expected)


# types -----------------------------------------------------------------------------------------
def test_a_whole_number_channel_without_scaling():
    count = program("Count", "Y := X;", In_X="INT", Out_Y="INT")
    m = card(model([count], {"Count/X": "Pulses", "Count/Y": "Y"}, {"Pulses": "INT", "Y": "INT"}), {**channel(scaling=None, quality_tag_id=None, deadband=10, limits={"over": 30000, "answer": "value", "value": -1}), "tag_id": "t-Pulses"})
    _, seen, _ = run(m, raw(0, 500), raw(100, 509), raw(200, 510), raw(300, 30001), raw(400, 501))
    assert seen["Pulses"] == [[0, 500], [200, 510], [300, -1], [400, 501]]
    for value in (1.5, 40000, "x", True, None):
        assert ("EVENT_VALUE", "events.0.value") in refused(m, study(100, [raw(0, value)])) or value is None
    assert refused(m, study(100, [raw(0, 5, "value")])) == [("EVENT_TARGET", "events.0.port")]


# outputs ---------------------------------------------------------------------------------------
def test_an_output_leaves_as_a_raw_number_and_is_named_when_it_leaves_its_two_points():
    valve = program("Valve", "Out := In_;", **{"In_In_": "REAL", "Out_Out": "REAL"})
    out = {"id": "ao", "name": "FV101", "direction": "output", "signal": "analog", "tag_id": "t-Valve", "scaling": {"raw_low": 20, "raw_high": 4, "low": 0, "high": 100}}
    m = card(model([valve], {"Valve/In_": "Ask", "Valve/Out": "Valve"}, {"Ask": "REAL", "Valve": "REAL"}), out)
    result, seen, found = run(m, event(100, "t-Ask", 25.0), event(300, "t-Ask", 125.0), event(500, "t-Ask", 100.0))
    assert seen["FV101 raw"] == [[0, 20.0], [200, 16.0], [400, 0.0], [600, 4.0]] and found == ["CHANNEL_OUTSIDE"] and "0 from 400 ms on" in result["notes"][0]["message"]
    assert result["channels"] == [{"id": "ao", "label": "FV101", "direction": "output", "tag": "Valve", "unit": None, "quality_tag": None, "parts": {"scaling": out["scaling"]}, "raw": 4.0, "value": 100.0}]
    assert refused(m, study(100, [event(0, "ao", 5)])) == [("EVENT_TARGET", "events.0.target_id")]


# what cannot be --------------------------------------------------------------------------------
def test_a_tag_has_one_source():
    writes = program("Write", "Level := 1.0;", Out_Level="REAL")
    m = card(model([READ, writes], {**LINKS, "Write/Level": "Level"}, TAGS), channel())
    _, _, found = R.run_study(m, study(100))
    assert [(d.code, d.element_ref["element_id"], d.element_ref["field"]) for d in found if d.severity == "error"] == [("CHANNEL_CONFLICT", "ai", "tag_id")]
    writes = program("Write", "Good := TRUE;", Out_Good="BOOL")
    m = card(model([READ, writes], {**LINKS, "Write/Good": "LevelOk"}, TAGS), channel())
    assert ("CHANNEL_CONFLICT", "quality_tag_id") in refused(m, study(100))


def test_events_that_do_not_fit_are_refused_by_name():
    m = plant(channel())
    for row, expected in ((event(0, "t-Level", 5.0), ("EVENT_TARGET", "events.0.target_id")), (event(0, "t-LevelOk", True), ("EVENT_TARGET", "events.0.target_id")), (raw(0, 1, "speed"), ("EVENT_TARGET", "events.0.port")),
                          (raw(0, 1, "updates"), ("EVENT_VALUE", "events.0.value")), (raw(0, True), ("EVENT_VALUE", "events.0.value")), (raw(0, "5"), ("EVENT_VALUE", "events.0.value")), (raw(0, 10**400), ("EVENT_VALUE", "events.0.value")),
                          (event(0, "nobody", 1), ("EVENT_TARGET", "events.0.target_id"))):
        assert refused(m, study(100, [row])) == [expected]
    _, _, found = R.run_study(m, study(100, [event(0, "t-Level", 5.0)]))
    assert found[0].message == "Channel LT101 gives Level its value. Give the raw value to the channel"


def test_a_plain_channel_changes_nothing():
    plain = card(model([READ], LINKS, TAGS), {k: v for k, v in channel().items() if k in ("id", "name", "direction", "signal", "tag_id")})
    row = study(500, [event(0, "t-Level", 5.0), event(200, "t-Level", 6.0)])
    before, after = R.run_study(model([READ], LINKS, TAGS), row), R.run_study(plain, row)
    assert before == after and "channels" not in after[0] and "notes" not in after[0]


def test_one_program_alone_sets_its_tags_itself_and_says_so():
    alone = {**study(500, [event(0, "t-Level", 5.0)]), "kind": "scan", "instance_id": "i-Read"}
    del alone["task_id"]
    _, seen, found = run_alone(plant(channel()), alone)
    assert seen["X"] == [[0, 5.0]] and found == ["CHANNEL_NOT_USED", "CHANNEL_NOT_USED"]
    assert refused(plant(channel()), {**alone, "events": [raw(0, 5)]}) == [("EVENT_TARGET", "events.0.target_id")]
    walk = Session(plant(channel()), alone)("scan")
    assert walk.tag("Level") == 5.0


def run_alone(m, row):
    result, trace, found = R.run_study(m, row)
    return result, signals(trace), [d.code for d in found]


def test_events_after_the_last_look_are_named():
    assert run(plant(channel()), raw(0, 1), raw(901, 5), raw(950, 6))[2] == ["EVENT_TOO_LATE"]


def test_equal_names_get_their_card_in_front():
    other = {**channel(quality_tag_id=None), "id": "ai2", "tag_id": "t-Copy2"}
    m = card(model([READ, program("Two", "Z := X;", In_X="REAL", Out_Z="REAL")], {**LINKS, "Two/X": "Copy2"}, {**TAGS, "Copy2": {"type": "REAL", "unit": "m"}}), channel())
    m["controllers"][0]["io_modules"].append({"id": "card2", "name": "Card 2", "channels": [{k: v for k, v in other.items() if v is not None}]})
    assert [c["label"] for c in run(m, raw(0, 0))[0]["channels"]] == ["Card LT101", "Card 2 LT101"]


# several tasks, restart, checkpoint, debugger ---------------------------------------------------
def test_several_tasks_look_when_they_start_and_keep_their_copy():
    fast = program("Fast", "F := X;", In_X="REAL", Out_F="REAL")
    slow = program("Slow", "S := X;", In_X="REAL", Out_S="REAL")
    m = card(cpu({"Quick": (10, 1, ["Fast"]), "Long": (50, 5, ["Slow"])}, [fast, slow], {"Level": {"type": "REAL", "unit": "m"}, "F": "REAL", "S": "REAL"}, {"Fast/X": "Level", "Slow/X": "Level", "Fast/F": "F", "Slow/S": "S"}),
             channel(quality_tag_id=None))
    # Long starts at 0 ms with 50 m and needs 25 ms. Quick interrupts it at 10 and 20 ms and sees the new value; Long goes on with its copy until 25 ms.
    _, seen, _, _ = go(m, ask(60, {"Long": 25}, [raw(0, 10000), raw(5, 20000)]))
    assert seen["F"] == [[0, 50.0], [10, 100.0]] and seen["S"] == [[0, 0.0], [25, 50.0]] and seen["Level"] == [[0, 50.0], [10, 100.0]]


def test_a_quality_tag_can_start_a_task():
    alarm = program("Alarm", "N := N + 1;", Out_N="INT")
    m = card(cpu({"Main": (100, 5, ["Read"]), "Back": ("LevelOk", 1, ["Alarm"])}, [READ, alarm], {**TAGS, "N": "INT"}, {**LINKS, "Alarm/N": "N"}), channel(limits={"under": 100, "answer": "last"}))
    _, seen, _, _ = go(m, ask(1000, {}, [raw(0, 500), raw(250, 0), raw(450, 500)]))
    assert seen["N"] == [[0, 1], [500, 2]]  # good at 0 ms, and again at 500 ms


def test_after_a_restart_the_channel_starts_again_while_the_world_went_on():
    m = card(cpu({"Main": (100, 5, ["Read"])}, [READ], TAGS, LINKS), channel(filter_ms=1000))
    row = {**ask(1000, {}, [raw(0, 0), raw(200, 20000), raw(400, 10000)]), "restarts": [{"time_ms": 350, "mode": "warm", "off_ms": 200}]}
    result, seen, _, _ = go(m, row)
    level = dict(map(tuple, seen["Level"]))
    assert level[300] == round32(100 * (1 - math.exp(-0.1))) and level[350] == 0.0 and level[550] == 50.0 and seen["Level"][-1] == [550, 50.0]
    assert seen["LT101 quality"] == [[0, "GOOD"], [350, "NO_VALUE"], [550, "GOOD"]] and result["channels"][0]["bad_ms"] == 200


def test_a_checkpoint_in_the_middle_goes_on_with_the_same_values():
    parts = {"filter_ms": 300, "deadband": 0.25, "stale_after_ms": 250, "limits": {"over": 19000, "answer": "last"}}
    events = [raw(0, 4000), raw(120, 16000), raw(330, 19500), raw(470, 8000), raw(610, False, "updates"), raw(900, True, "updates")]
    prepared = prepare_task(plant(channel(**parts)), study(1500, events), {}).value["run"]
    whole, rows = Controller(prepared), []
    for _ in range(15):
        whole.cycle()
        rows.append(copy.deepcopy(whole.tags))
    for cut in range(1, 15):
        first = Controller(prepared)
        for _ in range(cut):
            first.cycle()
        again = Controller.resume(prepared, json.loads(json.dumps(first.checkpoint())))
        for k in range(cut, 15):
            again.cycle()
            assert again.tags == rows[k]


def test_a_damaged_checkpoint_is_refused():
    prepared = prepare_task(plant(channel(filter_ms=300)), study(500, [raw(0, 4000)]), {}).value["run"]
    controller = Controller(prepared)
    controller.cycle()
    good = controller.checkpoint()
    for name in Input.FIELDS:
        for value in ("x", True, None, math.nan, -1, {}, 10**400):
            state = copy.deepcopy(good)
            if state["channels"][0][name] == value and type(state["channels"][0][name]) is type(value):
                continue
            state["channels"][0][name] = value
            try:
                Controller.resume(prepared, state).cycle()
            except DamagedState:
                pass
    for change in (lambda s: s.pop("channels"), lambda s: s["channels"].pop(), lambda s: s["channels"][0].pop("raw"), lambda s: s["channels"][0].update(why="FINE")):
        state = copy.deepcopy(good)
        change(state)
        with pytest.raises(DamagedState):
            Controller.resume(prepared, state)


def test_the_debugger_sees_the_same_values_and_can_hold_the_tag():
    m, row = plant(channel(filter_ms=200, limits={"over": 19000, "answer": "last"})), study(800, [raw(0, 0), raw(100, 10000), raw(500, 19500)])
    _, seen, _ = run(m, *row["events"], duration=800)
    s, found = Session(m, row), []
    for _ in range(8):
        s("scan")
        found.append((s.tag("Level"), s.tag("LevelOk"), s.tag("LT101 raw"), s.tag("LT101 quality")))

    def at(name, time):
        return [v for t, v in seen[name] if t <= time][-1]
    assert found == [tuple(at(n, 100 * k) for n in ("Level", "LevelOk", "LT101 raw", "LT101 quality")) for k in range(8)]
    s = Session(m, row)("scan")("scan", forces=[{"target_id": "t-Level", "value": 7.0}])
    assert s.tag("Level") == 7.0 and s.tag("Copy") == 7.0
    s("scan", forces=[])
    assert s.tag("Level") == at("Level", 200)


def test_damaged_channels_and_events_never_raise():
    rng = random.Random(1)
    parts = channel(filter_ms=100, deadband=1, stale_after_ms=100, limits={"under": 1, "over": 5, "answer": "value", "value": 3})
    for name in parts:
        for value in (None, "", "x", -1, 0, [], {}, True, 1e400, {"raw_low": 1}):
            m = plant({**parts, name: value} if value is not None else {k: v for k, v in parts.items() if k != name})
            _, _, found = R.run_study(m, study(300, [raw(0, 2), raw(100, rng.choice([1, 7, False]), rng.choice([None, "value", "updates"]))]))
            assert all(d.code and d.message for d in found)


def test_a_program_of_the_first_profile_alone_says_that_its_channel_takes_no_part():
    """The first profile has a builder of its own. Its study of one program must name the channel like every other one."""
    document = json.loads((Path(__file__).parents[4] / "examples/automation/plc_basics/automation.json").read_text(encoding="utf-8"))
    m, row = document["model"], next(s for s in document["studies"] if s["id"] == "starter-scan")
    controller = next(c for c in m["controllers"] if c["profile"]["profile_id"] == "quantic-st-0.1")
    resource = controller["resources"][0]
    used = next(c["tag_id"] for c in resource["program_instances"][0]["connections"] if next(v for u in m["program_units"] for v in u["variables"] if v["id"] == c["variable_id"])["section"] == "input"
                and c["tag_id"] not in {t for p in m["processes"] for t in p["wiring"].values()})
    before, _, _ = R.run_study(m, row)
    m["schema_version"] = "1.1.0"
    for wire in (c for card in controller["io_modules"] for c in card["channels"] if c["tag_id"] == used):
        wire["tag_id"] = None  # a tag has one source
    resource["tags"].append({"id": "level", "name": "Level", "type": "REAL"})
    controller["io_modules"].append({"id": "card", "name": "Card", "channels": [
        {"id": "ai", "name": "AI0", "direction": "input", "signal": "analog", "tag_id": "level", "filter_ms": 100, "quality_tag_id": used}]})
    result, _, found = R.run_study(m, row)
    assert result["status"] == "complete" and [d.code for d in found] == ["CHANNEL_NOT_USED"] and "channels" not in result
    assert result["signals"] == before["signals"]
