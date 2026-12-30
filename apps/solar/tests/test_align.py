import pytest

from apps.solar.align import align
from apps.solar.resources import parse
from apps.solar.tests.test_design import demo


def test_align_independent_meter_and_outage():
    a, b, c = "2024-01-01T10:00Z", "2024-01-01T10:30Z", "2024-01-01T11:00Z"
    w = f"start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c\n{a},{c},100,0,100,20\n"
    d = f"start,end,demand_kw,critical_kw\n{a},{b},4,2\n{b},{c},8,4\n"
    g = f"start,end,grid\n{a},{b},1\n{b},{c},0\n"
    r = align(w, d, g, demo()["resource"])
    rows, _ = parse(r)
    assert sum(row.demand_kw * row.hours for row in rows) == 6
    assert sum(row.critical_kw * row.hours for row in rows if not row.grid) == 2
    assert len(r.alignment.source_sha256) == 3
    with pytest.raises(ValueError, match="same period"):
        align(w, d, g.splitlines()[0] + "\n" + g.splitlines()[1], demo()["resource"])

    r.csv_text += "\n"
    with pytest.raises(ValueError, match="changed"):
        parse(r)
