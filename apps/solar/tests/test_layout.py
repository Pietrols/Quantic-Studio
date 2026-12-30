import pytest

from apps.solar.layout import Fill, Polygon, fill
from apps.solar.tests.test_design import Study, demo


def test_concave_boundary_and_exclusion():
    d = demo()
    polygon = {"points": [[1, 1], [29, 1], [29, 13], [10, 13], [10, 6], [1, 6]]}
    d["design"]["boundary"] = polygon
    with pytest.raises(ValueError, match="polygon boundary"):
        Study.model_validate(d)
    d["design"]["boundary"] = {"points": [[0, 0], [30, 0], [30, 14], [0, 14]]}
    d["design"]["polygon_exclusions"] = [{"points": [[3, 3], [4, 3], [4, 4], [3, 4]]}]
    with pytest.raises(ValueError, match="Polygon exclusion"):
        Study.model_validate(d)
    with pytest.raises(ValueError):
        Polygon(points=[(0, 0), (3, 3), (0, 3), (3, 0)])


def test_row_fill_respects_mppt_and_clearance():
    result, quantities = fill(
        Study.model_validate(demo()), Fill(count=4, gap_east_m=1, gap_south_m=1)
    )
    assert quantities["placed"] == 2
    assert quantities["modules"] == 20
    assert quantities["dc_kwp"] == 8
    assert result.design.strings[0].y == 1
    assert result.design.strings[1].y == 5
    Study.model_validate(result.model_dump())
