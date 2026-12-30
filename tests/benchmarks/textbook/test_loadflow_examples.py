"""Load flow against two worked examples (WP-3.19). The data stay in the private library; without it these tests skip."""
import cmath
import math

import pytest
from printed_answers import check
from private_fixtures import load_private_fixture
from qe_power.native.core import build_ybus, compile_model
from qe_power.native.loadflow.gauss_seidel import solve_gs
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.register import run_load_flow

METHODS = ("ac_newton_raphson", "ac_gauss_seidel", "ac_fast_decoupled_xb", "ac_fast_decoupled_bx")


def command(method):
    return {"schema_version": "1.0.0", "id": "example", "method": method, "initialization": "flat_start", "consider_q_limits": False, "automatic_tap_adjustment": "off",
            "automatic_shunt_adjustment": False, "load_voltage_dependency": False, "distributed_slack": "none", "tolerance_mva": 1e-4}


def reader(result):
    tables = {"terminals": {t["terminal_id"]: t for t in result["terminals"]}, "sources": {s["node_id"]: s for s in result["sources"]},
              "branches": {b["element_id"]: {s["side"]: s for s in b["sides"]} for b in result["branches"]}}

    def read(path):
        value = tables
        for key in path:
            value = value[key]
        return value
    return read


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("example", ["grainger-9-5", "glover-6-9"])
def test_every_method_gives_the_printed_answers(example, method):
    fixture = load_private_fixture(f"{example}.json")
    result, _ = run_load_flow(fixture["network"], command(method))
    assert result is not None and result["valid"], f"{example}: {method} did not converge"
    check(f"{example}, {method}", fixture["expected"], reader(result))
    # One unit in the last digit: the program of the book stops at a mismatch of about 0.1 MVA, and this bus is close to its limit.
    check(f"{example}, {method}, last digit", [v | {"half": 2 * v["half"]} for v in fixture.get("one_digit_off", [])], reader(result))


def stopped_after_one(solver, snapshot):
    """Voltages after exactly one iteration, by terminal: the tolerance lies between the mismatch before and after it."""
    before, after = (row["max_mismatch_pu"] for row in solver(snapshot, Options(1e-9, 1)).trace)
    assert after < before
    result = solver(snapshot, Options(snapshot.base_mva * (before + after) / 2, 1))
    assert result.iterations == 1 and result.valid
    return {name: complex(result.voltage[node]) for name, node in snapshot.terminal_to_node.items()}


def read_voltage(voltage):
    parts = {"vm_pu": abs, "va_degree": lambda v: math.degrees(cmath.phase(v)), "re": lambda v: v.real, "im": lambda v: v.imag}
    return lambda path: parts[path[1]](voltage[path[0]])


def test_first_newton_step_and_number_of_iterations():
    fixture = load_private_fixture("grainger-9-5.json")
    snapshot, first = compile_model(fixture["network"]).value, fixture["first_newton"]
    check("grainger-9-5, first Newton step", [v for v in first["values"] if v["path"] != ["bus-4", "va_degree"]], read_voltage(stopped_after_one(solve_nr, snapshot)))
    # The book prints a wrong sign for one angle of this step; its size is right.
    lone, = (v for v in first["values"] if v["path"] == ["bus-4", "va_degree"])
    assert abs(abs(read_voltage(stopped_after_one(solve_nr, snapshot))(lone["path"])) - abs(lone["value"])) <= lone["half"] * (1 + 1e-6)
    assert solve_nr(snapshot, Options(0.1, 10)).iterations <= first["iterations"]


def test_first_gauss_seidel_sweep():
    fixture = load_private_fixture("grainger-9-5.json")
    snapshot, first = compile_model(fixture["network"]).value, fixture["first_gauss_seidel"]
    voltage = stopped_after_one(lambda s, o: solve_gs(s, o, first["acceleration"]), snapshot)
    check("grainger-9-5, first Gauss-Seidel sweep", first["values"], read_voltage(voltage))


def test_admittance_matrix():
    fixture = load_private_fixture("glover-6-9.json")
    snapshot = compile_model(fixture["network"]).value
    y, place = build_ybus(snapshot).toarray(), snapshot.terminal_to_node
    for item in fixture["ybus"]:
        error = y[place[item["path"][0]], place[item["path"][1]]] - complex(*item["value"])
        assert max(abs(error.real), abs(error.imag)) <= item["half"] * (1 + 1e-6), "glover-6-9: " + "/".join(item["path"])
