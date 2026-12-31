import json
from pathlib import Path

import pytest
from qe_core.migrate import network_v02_to_v1, project_v1_to_v02


@pytest.mark.parametrize("path", [p for p in sorted(Path("examples").rglob("*.json")) if "buses" in json.loads(p.read_text())])
def test_legacy_examples(path):
    old = json.loads(path.read_text())
    new, errors = network_v02_to_v1(old, frequency_hz=50)
    assert new is not None
    assert not [e for e in errors if e.severity == "error"]
    projected, errors = project_v1_to_v02(new)
    assert not errors
    assert projected["base_mva"] == old["base_mva"]
    for group in ("lines", "transformers", "loads", "generators", "external_grids", "shunts"):
        assert projected[group] == old.get(group, [])


@pytest.mark.parametrize("kind", ["generators", "external_grids"])
def test_a_source_at_a_bus_that_is_not_there_is_named(kind):
    old = next(d for p in sorted(Path("examples").rglob("*.json")) if (d := json.loads(p.read_text())) and "buses" in d and d.get(kind))
    old[kind][0]["bus_id"] = "nowhere"
    new, errors = network_v02_to_v1(old, frequency_hz=50)
    assert new is None and [e.code for e in errors] == ["UNKNOWN_BUS"] and "nowhere" in errors[0].message
