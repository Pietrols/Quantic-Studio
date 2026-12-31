import copy

import pytest
from qe_core.simulation import (
    fingerprint,
    to_unit,
    validate_diagram,
    validate_model,
    validate_result,
)

PORTS = {"source": {"out": "output"}, "gain": {"in": "input", "out": "output"}, "scope": {"in": "input"},
         "resistor": {"p": "electrical", "n": "electrical"}, "shaft": {"flange": "rotational"}}


def describe(element, model):
    if element["type"] not in PORTS:
        raise ValueError(f"Unknown type {element['type']!r}")
    return PORTS[element["type"]]


def model():
    return {"schema_version": "1.0.0", "model_id": "m", "name": "Model", "root_system": "main",
            "parameters": [{"name": "K", "value": 2, "unit": "V"}],
            "systems": [{"id": "main", "elements": [{"id": "s", "type": "source"}, {"id": "g", "type": "gain", "parameters": {"gain": "K"}},
                                                    {"id": "r1", "type": "resistor"}, {"id": "r2", "type": "resistor"}],
                         "lines": [{"id": "l1", "from": {"element": "s", "port": "out"}, "to": [{"element": "g", "port": "in"}]}],
                         "nodes": [{"id": "n1", "kind": "electrical", "terminals": [{"element": "r1", "port": "p"}, {"element": "r2", "port": "p"}]}]}],
            "solver": {"method": "rk4", "stop_s": 1, "step_s": 0.1}}


def codes(m):
    return [d.code for d in validate_model(m, describe)]


def test_a_sound_model_has_no_diagnostic():
    assert codes(model()) == []


def change(path, value):
    m = model()
    node = m
    for part in path[:-1]:
        node = node[part]
    if value is None:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return m


MAIN = ("systems", 0)


@pytest.mark.parametrize("path, value, code", [
    (("schema_version",), "2.0.0", "SCHEMA_VERSION"),
    (("root_system",), "other", "MISSING_LINK"),
    ((*MAIN, "elements", 1, "id"), "s", "DUPLICATE_ID"),
    ((*MAIN, "nodes", 0, "id"), "l1", "DUPLICATE_ID"),
    ((*MAIN, "elements", 1, "type"), "gian", "ELEMENT_TYPE"),
    ((*MAIN, "elements", 1, "system"), "nowhere", "MISSING_LINK"),
    ((*MAIN, "elements", 1, "system"), "main", "RECURSIVE_SYSTEM"),
    ((*MAIN, "lines", 0, "from", "element"), "x", "MISSING_LINK"),
    ((*MAIN, "lines", 0, "from", "port"), "x", "MISSING_PORT"),
    ((*MAIN, "lines", 0, "from"), {"element": "g", "port": "in"}, "PORT_KIND"),
    ((*MAIN, "lines", 0, "to", 0), {"element": "r1", "port": "n"}, "PORT_KIND"),
    ((*MAIN, "nodes", 0, "kind"), "rotational", "PORT_KIND"),
    ((*MAIN, "nodes", 0, "terminals", 1), {"element": "r1", "port": "p"}, "TERMINAL_JOINED_TWICE"),
    ((*MAIN, "lines", 0, "to"), [{"element": "g", "port": "in"}] * 2, "INPUT_DRIVEN_TWICE"),
    (("parameters",), [{"name": "K", "value": 1}, {"name": "K", "value": 2}], "DUPLICATE_NAME"),
    (("parameters", 0, "unit"), "furlongish", "UNIT_UNKNOWN"),
    (("solver", "stop_s"), 0, "TIME_RANGE"),
    (("solver", "stop_s"), None, "SCHEMA_INVALID"),
    (("solver", "stop_s"), float("inf"), "NONFINITE"),
])
def test_each_fault_is_named(path, value, code):
    found = validate_model(change(path, value), describe)
    assert code in [d.code for d in found]
    assert all(d.element_ref["element_id"] and d.element_ref["field"] for d in found)


def test_display_text_and_order_do_not_change_the_fingerprint_but_values_do():
    a, b = model(), model()
    b["name"], b["description"] = "Other", "text"
    b["systems"][0]["elements"].reverse()
    b["systems"][0]["elements"][0]["name"] = "shown"
    b["systems"][0]["nodes"][0]["terminals"].reverse()
    assert fingerprint(a) == fingerprint(b)
    for path, value in ((("parameters", 0, "value"), 3), (("parameters", 0, "name"), "J"), (("solver", "step_s"), 0.2)):
        assert fingerprint(change(path, value)) != fingerprint(a)


def test_a_drawing_holds_positions_only():
    d = {"schema_version": "1.0.0", "model_id": "m", "sheets": [{"system": "main", "symbols": [{"element": "s", "x": 1, "y": 2, "rotation": 90}],
                                                                "routes": [{"connection": "l1", "points": [{"x": 0, "y": 0}]}]}]}
    assert validate_diagram(d, model()) == []
    for part, key in (("symbols", "element"), ("routes", "connection")):
        bad = copy.deepcopy(d)
        bad["sheets"][0][part][0][key] = "gone"
        assert [x.code for x in validate_diagram(bad, model())] == ["MISSING_LINK"]
    assert validate_diagram({**d, "model_id": "z"}, model())[0].code == "MISSING_LINK"


def test_units_convert_or_are_refused():
    assert to_unit(5, "mH", "H") == pytest.approx(0.005)
    assert to_unit(25, "degC", "kelvin") == pytest.approx(298.15)
    with pytest.raises(ValueError, match="does not convert"):
        to_unit(5, "mH", "farad")


def test_result_contract():
    r = {"schema_version": "1.0.0", "model_id": "m", "study": "transient", "status": "complete", "fidelity": [], "solver": {"method": "rk4"},
         "diagnostics": [], "working": [], "provenance": {"solver_name": "a", "solver_version": "1", "input_hash_sha256": "0", "timestamp": "t"}}
    assert validate_result(r) == []
    assert validate_result({**r, "status": "fine"})[0].code == "SCHEMA_INVALID"
