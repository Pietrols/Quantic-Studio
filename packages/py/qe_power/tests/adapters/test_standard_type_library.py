"""The shipped standard types are those of pandapower, and give its load flow (WP-3.42)."""
import json

import numpy as np
import pytest
from qe_core.library import libraries, type_for
from qe_power.adapters.pandapower.standard_types import library, standard_type_flow
from qe_power.native.loadflow.register import run_load_flow

SHIPPED = libraries()["standard-types"]
FLOW = {"schema_version": "1.0.0", "id": "lf", "method": "ac_newton_raphson", "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
        "automatic_shunt_adjustment": False, "load_voltage_dependency": False, "distributed_slack": "none", "tolerance_mva": 1e-9}
KINDS = ("switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines", "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "scenarios")


def test_the_shipped_file_is_what_the_converter_makes():
    assert json.loads(json.dumps(library())) == SHIPPED


def network(entry, levels, loads):
    group = entry["group"]
    model = {"schema_version": "1.1.0", "network_id": "t", "base_mva": 100, "types": {group: [type_for(SHIPPED, entry, 50)]}, "grids": [{"id": "g", "name": "g", "frequency_hz": 50}],
             "terminals": [{"id": f"n{k}", "name": "n", "grid_id": "g", "nominal_kv": kv, "phase_technology": "ABC", "usage": "busbar"} for k, kv in enumerate(levels)], **{k: [] for k in KINDS}}
    at = [{"terminal": f"n{k}"} for k in range(len(levels))]
    model["external_grids"] = [{"id": "Q", "name": "Q", "bus": at[0], "control": "slack", "v_setpoint_pu": 1.02}]
    model["loads"] = [{"id": f"Z{k}", "name": "Z", "bus": at[k], "model": "constant_power", "p_mw": p, "q_mvar": q} for k, p, q in loads]
    return model, at


@pytest.mark.parametrize("entry", SHIPPED["types"], ids=lambda e: e["id"])
def test_each_type_gives_the_load_flow_of_the_reference(entry):
    data, group = entry["data"], entry["group"]
    if group in ("line", "cable"):
        kv = 0.4 if data["max_current_ka"] < 0.3 and "0.4" in entry["name"] or "SE" in entry["name"] else 20
        size = 0.5 * kv * data["max_current_ka"]
        levels, loads = (kv, kv), [(1, 0.8 * size, 0.3 * size)]
        model, at = network(entry, levels, loads)
        model["lines"] = [{"id": "E", "name": "E", "from": at[0], "to": at[1], "model": "type", "type_id": entry["id"], "type_kind": group, "length_km": 0.3}]
    elif group == "transformer_2w":
        levels, loads = (data["vn_hv_kv"], data["vn_lv_kv"]), [(1, 0.7 * data["sn_mva"], 0.3 * data["sn_mva"])]
        model, at = network(entry, levels, loads)
        model["transformers_2w"] = [{"id": "E", "name": "E", "hv": at[0], "lv": at[1], "model": "type", "type_id": entry["id"], "tap_position": 2 if "tap_max" in data else None}]
        model["transformers_2w"][0] = {k: v for k, v in model["transformers_2w"][0].items() if v is not None}
    else:
        levels = (data["vn_hv_kv"], data["vn_lv_kv"], data["vn_tv_kv"])
        loads = [(1, 15, 5), (2, 20, 8)]
        model, at = network(entry, levels, loads)
        model["transformers_3w"] = [{"id": "E", "name": "E", "hv": at[0], "lv": at[1], "tv": at[2], "model": "type", "type_id": entry["id"], "tap_position": 2}]
    vm, va = standard_type_flow(group, entry["name"], levels, loads)
    result, notes = run_load_flow(model, FLOW)
    assert result is not None and result["valid"], [d.message for d in notes]
    ours = np.array([t["vm_pu"] for t in result["terminals"]])
    assert ours == pytest.approx(vm, abs=2e-6)
    assert np.exp(1j * np.radians([t["va_degree"] for t in result["terminals"]])) == pytest.approx(np.exp(1j * np.radians(va)), abs=2e-6)
