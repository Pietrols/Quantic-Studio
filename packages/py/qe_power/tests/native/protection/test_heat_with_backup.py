"""Does an element survive when a device fails? Worked by hand on a ring of three lines (WP-3.70)."""
import math

import pytest
from qe_core.studies.plant import validate_study_result
from qe_power.native.study import run_plant_study
from test_relay_operation import command, fault, radial, relay

GRID, LINE = 11 ** 2 / 200 / math.hypot(1, 0.1) * complex(0.1, 1), complex(0.2, 0.4)
V = 11 / math.sqrt(3)


def fixed(name, element, side, seconds, pickup=100):
    return relay(name, element, side, pickup, seconds, "definite_time")


def study(network, devices, faults, **limit):
    asked = command(devices, faults) | {"withstands": [{"element_id": "ab", "side": "from", "ka": 10, "seconds": 0.3} | limit]}
    result, notes = run_plant_study(network, asked)
    assert result, [n.message for n in notes]
    assert validate_study_result(result) == []
    rows = next(t for t in result["tables"] if t["title"] == "Heat until the fault is cleared")["rows"]
    return [r["cells"][2:] for r in rows], [(v["kind"], v["value"]) for v in result["violations"]], result["messages"]


def test_heat_of_the_backup_by_hand():
    """Fault at b. The relay of the line needs 0.1 + 0.06 s, the one of the grid 0.5 + 0.06 s, at the same current."""
    devices, asked = [fixed("L", "ab", "from", 0.1), fixed("G", "grid-a", "bus", 0.5)], [fault("b")]
    amps = V / abs(GRID + LINE)
    (row,), wrong, notes = study(radial(1), devices, asked, with_backup=True)
    first, backup = amps ** 2 * 0.16, amps ** 2 * 0.56
    assert first < 30 or backup < 30  # kA2 s, otherwise the limits below say nothing
    assert row == [pytest.approx(first, rel=1e-6), pytest.approx(backup, rel=1e-6), 30, pytest.approx(100 * first / 30, rel=1e-6), "yes", "yes"] and wrong == [] and not any("survives only" in n for n in notes)

    limit = {"ka": math.sqrt((first + backup) / 2), "seconds": 1}  # between both
    (row,), wrong, notes = study(radial(1), devices, asked, **limit, with_backup=True)
    assert row[4:] == ["yes", "no"] and wrong == [("f: heat in ab when a first device fails", pytest.approx(backup, rel=1e-6))]
    (row,), wrong, notes = study(radial(1), devices, asked, **limit)
    assert row[4:] == ["yes", "no"] and wrong == [] and "f: ab survives only if every device that opens first works" in notes


def test_one_failure_can_be_worse_than_two():
    """Ring a-b-c-a, fault at b: one way over one line, the other over two. Relays at a for ab and at c for cb, both 0.3 s, the grid after 1 s.
    When only the relay of ab fails, the other way opens and the whole current goes through ab. When both fail, they go on sharing it."""
    devices = [fixed("A", "ab", "from", 0.3), fixed("C", "bc", "to", 0.3), fixed("G", "grid-a", "bus", 1.0)]
    (row,), _, _ = study(radial(2, ring=True), devices, [fault("b")])
    shared, alone = V / abs(GRID + LINE * 2 / 3) * 2 / 3, V / abs(GRID + LINE)
    one, both = shared ** 2 * 0.36 + alone ** 2 * 0.70, shared ** 2 * 1.06
    assert one > 1.3 * both and row[1] == pytest.approx(one, rel=1e-6)


def test_a_current_that_never_stops_is_no_heat_of_zero():
    (row,), wrong, _ = study(radial(1), [fixed("L", "ab", "from", 0.1)], [fault("b")], with_backup=True)
    assert row[1] is None and row[4:] == ["yes", "not cleared"] and wrong == [("f: heat in ab when a first device fails has no end", None)]
    (row,), wrong, notes = study(radial(1), [fixed("L", "ab", "from", 0.1)], [fault("b")])  # not asked for: named, and no violation (Codex, review of PR 135)
    assert row[4:] == ["yes", "not cleared"] and wrong == [] and "f: ab survives only if every device that opens first works" in notes


def test_an_element_beside_a_fault_that_goes_on_carries_nothing():
    """Nothing clears the fault at c, but the line ab was switched off: its heat has an end."""
    network = radial(2, grids=("a", "c"))
    (row,), _, _ = study(network, [fixed("L", "ab", "from", 0.1)], [fault("c")])
    assert row[0] == pytest.approx((V / abs(GRID + 2 * LINE)) ** 2 * 0.16, rel=1e-6)


def test_a_breaker_still_opening_when_the_run_stops_has_not_opened():
    """A fuse melts after 1 s but clears only after 2000 s, beyond the longest time of the run. Its current goes on, so the heat has no end (Codex, review of PR 135)."""
    points = [{"amperes": 1000, "seconds": 1}, {"amperes": 10000, "seconds": 1}]
    fuse = relay("F", "ab", "from") | {"curve": "points", "pickup_a": None, "time_setting": None, "points": points,
                                        "clearing_points": [p | {"seconds": 2000} for p in points], "breaker_s": 0}
    (row,), _, _ = study(radial(1), [fuse], [fault("b")], ka=10, seconds=1)
    assert row[0] is None and row[4] == "not cleared"
