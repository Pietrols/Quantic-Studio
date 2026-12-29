import json
from pathlib import Path

import pytest

from apps.solar.design import Study


def demo():
    return json.loads((Path(__file__).parents[1] / "demo.json").read_text())


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("x", 24, "Overlap"),
        ("y", 6, "Overlap"),
        ("x", 0, "setback"),
        ("id", "S2", "Duplicate"),
        ("modules", 12, "Cold Voc"),
        ("modules", 7, "Hot Vmp"),
    ],
)
def test_checks(field, value, message):
    data = demo()
    assert Study.model_validate(data).design.variant == "base"
    data["design"]["strings"][0][field] = value
    if value == 24:
        data["design"]["strings"][0]["width"] = 2
    with pytest.raises(ValueError, match=message):
        Study.model_validate(data)


def test_mppt():
    data = demo()
    data["design"]["strings"][0]["mppt"] = "B"
    data["design"]["mppt_max_a"] = 20
    with pytest.raises(ValueError, match="current"):
        Study.model_validate(data)
