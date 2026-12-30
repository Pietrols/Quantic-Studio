import json
from pathlib import Path

from qe_power.native.core import prepare
from qe_power.native.topology import find_islands


def test_open_branch_exposes_unsupplied_terminal():
    model = json.loads(Path("packages/py/qe_core/tests/power/radial.json").read_text())
    model["lines"][1]["out_of_service"] = True
    snapshot = prepare(model).value
    islands = find_islands(snapshot)
    assert [(island.nodes, island.status) for island in islands] == [((0,1),"supplied"),((2,),"unsupplied")]
    assert islands[1].reference is None
    assert islands[0].branches == ("l1",)
