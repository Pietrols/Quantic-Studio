"""Network v1 selection rules: grids, dead terminals and shared voltage control."""
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from qe_power.native.core import prepare


def radial():
    return json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())


def two_grids():
    """Two copies of the radial feeder; the second one sits in grid g2 with suffix _b."""
    model = radial()
    model["grids"].append({"id": "g2", "name": "g2", "frequency_hz": 50})
    for kind in ("terminals", "lines", "loads", "external_grids"):
        for row in deepcopy(model[kind]):
            row["id"] += "_b"
            for side in ("from", "to", "bus"):
                if side in row:
                    row[side]["terminal"] += "_b"
            if kind == "terminals":
                row["grid_id"] = "g2"
            model[kind].append(row)
    return model


def machine(identifier, terminal="t2", **fields):
    return {"id": identifier, "name": identifier, "bus": {"terminal": terminal},
            "control": "voltage", "p_mw": 0.2, "v_setpoint_pu": 1.0, **fields}


def test_selecting_one_grid_equals_that_grid_alone():
    chosen, alone = prepare(two_grids(), grid_ids=["g1"]), prepare(radial())
    assert chosen.ok and chosen.diagnostics == []
    assert chosen.value.node_ids == alone.value.node_ids
    assert chosen.value.branches == alone.value.branches
    np.testing.assert_array_equal(chosen.value.p, alone.value.p)


def test_tie_to_unselected_grid_is_left_out_with_a_named_warning():
    model = two_grids()
    tie = deepcopy(model["lines"][0])
    tie.update(id="tie", **{"from": {"terminal": "t3"}, "to": {"terminal": "t3_b"}})
    model["lines"].append(tie)
    outcome = prepare(model, grid_ids=["g1"])
    assert outcome.ok and outcome.value.excluded == ("tie",)
    (warning,) = outcome.diagnostics
    assert (warning.severity, warning.element_ref["element_id"]) == ("warning", "tie")
    assert "t3_b" in warning.message


def test_unknown_grid_is_named():
    outcome = prepare(radial(), grid_ids=["absent"])
    assert not outcome.ok
    assert (outcome.diagnostics[0].code, outcome.diagnostics[0].element_ref["element_id"]) == ("UNKNOWN_GRID", "absent")


def test_busbar_outage_drops_and_records_its_equipment():
    model = radial()
    model["terminals"][2]["out_of_service"] = True
    outcome = prepare(model)
    assert outcome.ok
    assert outcome.value.node_ids == ("t1", "t2")
    assert set(outcome.value.excluded) == {"l2", "load1"}
    assert {d.severity for d in outcome.diagnostics} == {"warning"}
    assert not outcome.value.p.any()


def test_parallel_machines_share_one_controlled_busbar():
    model = radial()
    model["synchronous_machines"] = [machine("sg1"), machine("sg2", p_mw=0.3)]
    outcome = prepare(model)
    assert outcome.ok
    assert outcome.value.kinds[1] == "pv"
    assert outcome.value.p[1] == pytest.approx(0.5 / 100, abs=1e-15)


def test_slack_takes_priority_over_a_machine_on_the_same_busbar():
    model = radial()
    model["external_grids"][0]["va_setpoint_degree"] = 10
    model["synchronous_machines"] = [machine("sg1", "t1")]
    snapshot = prepare(model).value
    assert snapshot.kinds[0] == "slack"
    assert snapshot.va[0] == pytest.approx(np.deg2rad(10))


def test_conflicting_setpoints_name_the_machine():
    model = radial()
    model["synchronous_machines"] = [machine("sg1"), machine("sg2", v_setpoint_pu=1.02)]
    outcome = prepare(model)
    assert not outcome.ok
    (error,) = outcome.diagnostics
    assert (error.element_ref["element_id"], error.element_ref["field"]) == ("sg2", "v_setpoint_pu")
    assert "sg1" in error.message


def test_conflicting_slack_angles_are_rejected():
    model = radial()
    other = deepcopy(model["external_grids"][0])
    other.update(id="second", va_setpoint_degree=5)
    model["external_grids"].append(other)
    outcome = prepare(model)
    assert [d.element_ref["field"] for d in outcome.diagnostics] == ["va_setpoint_degree"]
