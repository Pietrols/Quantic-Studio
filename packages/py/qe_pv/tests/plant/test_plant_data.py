"""Outlines from CAD files and the comparison with a meter, against small cases written by hand (Phase 4)."""
import json
import math
import random
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from qe_pv.plant.cad import DrawingError, read_dxf
from qe_pv.plant.measured import MeasuredError, compare


def dxf(entities, unit=4):
    return "\n".join(["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", str(unit), "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES", *entities, "0", "ENDSEC", "0", "EOF", ""])


def light(points, layer="ROOF", closed=1, more=()):
    return ["0", "LWPOLYLINE", "8", layer, "90", str(len(points)), "70", str(closed), *more, *(x for p in points for x in ("10", str(p[0]), "20", str(p[1]), *(("42", str(p[2])) if len(p) > 2 else ())))]


def test_outlines_in_millimetres():
    found = read_dxf(dxf(light([(0, 0), (30000, 0), (30000, 12000), (0, 12000)])))
    assert found["unit_known"] and found["unit_m"] == 0.001
    assert found["shapes"] == [{"layer": "ROOF", "closed": True, "points": [[0, 0], [30, 0], [30, 12], [0, 12]]}]
    assert read_dxf(dxf(light([(0, 0), (30, 0), (30, 12)]), unit=0), 1.0)["shapes"][0]["points"][1] == [30, 0]
    assert read_dxf(dxf(light([(0, 0), (30, 0)]), unit=0))["unit_known"] is False


def test_old_polylines_circles_arcs_and_what_is_left_out():
    old = ["0", "POLYLINE", "8", "WALL", "66", "1", "10", "0", "20", "0", "70", "1"]
    for x, y in ((1, 1), (5, 1), (5, 4)):
        old += ["0", "VERTEX", "8", "WALL", "10", str(x), "20", str(y)]
    old += ["0", "SEQEND"]
    circle = ["0", "CIRCLE", "8", "TANK", "10", "10", "20", "20", "40", "3", "0", "CIRCLE", "67", "1", "8", "FRAME", "10", "0", "20", "0", "40", "9"]
    half = light([(0, 0, 1), (4, 0)], "ARC")  # bulge 1 is half a circle, against the clock: it runs below the line
    paper = light([(0, 0), (1, 0), (1, 1)], "FRAME", more=("67", "1"))
    back = [*light([(1, 2), (3, 2), (3, 5)], "BACK"), "230", "-1.0"]
    text = ["0", "TEXT", "8", "ROOF", "10", "0", "20", "0", "1", "hello"]
    found = read_dxf(dxf(old + circle + text + half + paper + back, unit=6))
    by = {s["layer"]: s for s in found["shapes"]}
    assert set(by) == {"WALL", "TANK", "ARC", "BACK"} and found["skipped"] == {"TEXT": 1}
    assert by["WALL"] == {"layer": "WALL", "closed": True, "points": [[1, 1], [5, 1], [5, 4]]}
    assert all(math.hypot(x - 10, y - 20) == pytest.approx(3, abs=1e-3) for x, y in by["TANK"]["points"]) and len(by["TANK"]["points"]) == 24
    arc = by["ARC"]["points"]
    assert all(math.hypot(x - 2, y) == pytest.approx(2, abs=1e-3) for x, y in arc) and min(y for _, y in arc) == pytest.approx(-2, abs=0.02) and max(y for _, y in arc) <= 1e-9
    assert by["BACK"]["points"] == [[-1, 2], [-3, 2], [-3, 5]]


def test_a_repeated_first_corner_closes_the_outline():
    shape = read_dxf(dxf(light([(0, 0), (3, 0), (3, 3), (0, 0)], closed=0), unit=6))["shapes"][0]
    assert shape["closed"] and shape["points"] == [[0, 0], [3, 0], [3, 3]]


@pytest.mark.parametrize("text, says", [("AutoCAD Binary DXF\r\n\x1a\x00", "binary"), ("hello\nworld\n", "not a group code"), (dxf(["0", "LINE", "8", "A"]), "JOIN")])
def test_drawings_that_cannot_be_read(text, says):
    with pytest.raises(DrawingError, match=says):
        read_dxf(text)


ZONE = ZoneInfo("Africa/Lusaka")


def test_damaged_drawings_give_a_reason_and_never_a_number_that_is_none():
    """Any value of a good drawing replaced by nonsense: a reason, or outlines that JSON can hold (review of PR 102)."""
    good = dxf(light([(0, 0, 0.5), (30, 0), (30, 12), (0, 12)]) + ["0", "CIRCLE", "8", "TREES", "10", "5", "20", "5", "40", "2"] + ["0", "POLYLINE", "8", "OLD", "70", "1", *(x for k in range(3) for x in ("0", "VERTEX", "10", str(k), "20", str(k * k))), "0", "SEQEND"], unit=6).split("\n")
    for text in ("nan", "inf", "-Infinity", "1e400"):
        with pytest.raises(DrawingError, match="is no coordinate"):
            read_dxf(dxf(light([(0, 0), (text, 0), (3, 3)]), unit=6))
    rng, refused = random.Random(6), 0
    for _ in range(3000):
        bad = list(good)
        for _ in range(rng.choice([1, 1, 2, 5])):
            bad[rng.randrange(len(bad))] = rng.choice(["nan", "inf", "-inf", "1e400", "1e300", "-1", "0", "", "x", "10", "20", "40", "42", "70", "230", "VERTEX", "CIRCLE"])
        try:
            json.dumps(read_dxf("\n".join(bad)), allow_nan=False)
        except DrawingError:
            refused += 1
    assert 1000 < refused < 3000


def series(kw, start="2025-03-01T00:00:00Z", step=60):
    return {"start_utc": start, "step_minutes": step, "columns": {"meter_kw": kw}}


def test_same_dates_hour_by_hour():
    """Two days. The meter reads quarter hours, starts six hours later, shows 10 percent less, and fails for three hours."""
    sun = [0] * 6 + [10, 20, 30, 40, 40, 30, 20, 10] + [0] * 10
    calculated = sun * 3
    meter = [0.9 * v for v in calculated for _ in range(4)][24:]
    for k in range((24 + 8) * 4 - 24, (24 + 11) * 4 - 24):
        meter[k] = 0.0
    r = compare(series(calculated), {"start_utc": "2025-03-01T06:00:00Z", "step_minutes": 15, "kw": meter}, ZONE, True)
    whole, lost = 3 * 200, 30 + 40 + 40
    assert r["hours"] == 66 and r["calculated_kwh"] == pytest.approx(whole) and r["measured_kwh"] == pytest.approx(0.9 * (whole - lost))
    assert r["difference_percent"] == pytest.approx(100 * (whole / (0.9 * (whole - lost)) - 1))
    h = r["hourly"]
    assert h["hours_apart"] == 3 and h["lost_when_apart_kwh"] == pytest.approx(lost) and h["days_apart"] == ["2025-03-02"]
    assert h["difference_without_percent"] == pytest.approx(100 * (1 / 0.9 - 1))
    each = [0.1 * v for v in calculated[6:]]
    for k in (26, 27, 28):
        each[k] = calculated[6 + k]
    assert h["spread_percent"] == pytest.approx(100 * math.sqrt(sum(x * x for x in each) / 66) / (0.9 * (whole - lost) / 66))
    assert [m["month"] for m in r["months"]] == ["2025-03"]


def test_a_typical_year_only_by_whole_months():
    """The typical year gives 1 kW always. The meter covers 20 January to 10 April 2023 with 2 kW: only February and March count."""
    first = datetime(2023, 1, 19, 22, tzinfo=UTC)
    n = int((datetime(2023, 4, 9, 22, tzinfo=UTC) - first) / timedelta(hours=1))
    r = compare(series([1.0] * 8760, "2004-12-31T22:00:00Z"), {"start_utc": "2023-01-19T22:00:00Z", "step_minutes": 60, "kw": [2.0] * n}, ZONE, False)
    assert [(m["month"], m["calculated_kwh"], m["measured_kwh"]) for m in r["months"]] == [("2023-02", 28 * 24, 2 * 28 * 24), ("2023-03", 31 * 24, 2 * 31 * 24)]
    assert r["hourly"] is None and r["difference_percent"] == pytest.approx(-50)


def always(kw, start, days_):
    return {"start_utc": start, "step_minutes": 60, "kw": [float(kw)] * (24 * days_)}


def test_part_of_a_month_is_never_set_beside_a_whole_one():
    """The case of the review: one day of 1 kW beside a February of 1 kW is no deficit of 96 percent. It is refused. Two whole months beside a longer meter count alone."""
    february = always(1, "2025-01-31T22:00:00Z", 28)
    for hours in (24, 24 * 20, 24 * 27):
        with pytest.raises(MeasuredError, match="study covers no whole month"):
            compare(series([1.0] * hours, "2025-01-31T22:00:00Z"), february, ZONE, False)
    r = compare(series([1.0] * 24 * (28 + 20), "2025-01-31T22:00:00Z"), always(1, "2025-01-31T22:00:00Z", 59), ZONE, False)
    assert [m["month"] for m in r["months"]] == ["2025-02"] and r["difference_percent"] == pytest.approx(0)
    with pytest.raises(MeasuredError, match="of the same name"):
        compare(series([1.0] * 24 * 28, "2025-01-31T22:00:00Z"), always(1, "2025-05-31T22:00:00Z", 30), ZONE, False)


def test_leap_day_and_a_year_that_starts_in_greenwich():
    """A steady 1 kW must give no difference: not for the 29 February of 2024, and not when the file starts at midnight in Greenwich, two hours into the local January."""
    for start in ("2024-12-31T22:00:00Z", "2005-01-01T00:00:00Z"):
        r = compare(series([1.0] * 8760, start), always(1, "2023-12-31T22:00:00Z", 366), ZONE, False)
        assert len(r["months"]) == 12 and r["months"][1]["calculated_kwh"] == pytest.approx(29 * 24) and r["hours"] == 366 * 24
        assert all(m["calculated_kwh"] == pytest.approx(m["measured_kwh"]) for m in r["months"])
    # Clocks that change: March of 743 hours in Berlin is a whole month.
    berlin = ZoneInfo("Europe/Berlin")
    r = compare(series([1.0] * 8760, "2024-12-31T23:00:00Z"), always(1, "2024-12-31T23:00:00Z", 365), berlin, False)
    assert len(r["months"]) == 12 and max(abs(m["calculated_kwh"] / m["measured_kwh"] - 1) for m in r["months"]) < 0.0015


def test_what_cannot_be_compared():
    meter = {"start_utc": "2024-03-01T00:00:00Z", "step_minutes": 60, "kw": [1.0] * 48}
    with pytest.raises(MeasuredError, match="less than one day"):
        compare(series([1.0] * 48), meter, ZONE, True)
    with pytest.raises(MeasuredError, match="no whole month"):
        compare(series([1.0] * 8760, "2023-12-31T22:00:00Z"), meter, ZONE, False)
    with pytest.raises(MeasuredError, match="no energy"):
        compare(series([1.0] * 48, "2024-03-01T00:00:00Z"), meter | {"kw": np.zeros(48).tolist()}, ZONE, True)
