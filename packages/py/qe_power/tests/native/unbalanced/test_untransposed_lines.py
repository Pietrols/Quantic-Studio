"""Untransposed lines: the IEEE 4-node test feeder with its published voltages, and hand checks (WP-3.30, CC-20).

Data and answers of the feeder: IEEE PES distribution test feeders, 4-bus cases, unbalanced loading, step-down, as printed in the
validation of the Modelica Buildings library, Lawrence Berkeley National Laboratory. The publisher calls a match good below 0.05 %,
which is the tolerance here. Of 36 voltages 35 agree within 1 V; one of the star-delta case differs by 1.9 V.
"""
import math

import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command
from qe_power.native.study import run_plant_study
from test_unbalanced_load_flow import KINDS, command, load, network, solve

MILE, FOOT = 1.609344, 0.0003048
# ohm per mile: aa, ab, ac, bb, bc, cc
FOUR_WIRE = (0.4576 + 1.078j, 0.1559 + 0.5017j, 0.1535 + 0.3849j, 0.4666 + 1.0482j, 0.158 + 0.4236j, 0.4615 + 1.0651j)
THREE_WIRE = (0.4013 + 1.4133j, 0.0953 + 0.8515j, 0.0953 + 0.7266j, 0.4013 + 1.4133j, 0.0953 + 0.7802j, 0.4013 + 1.4133j)
LOADS = ((1.275, 0.85), (1.8, 0.9), (2.375, 0.95))


def matrix(name, values, per=1.0):
    aa, ab, ac, bb, bc, cc = (z / per for z in values)
    return {"line_id": name} | {f"{part}_{k}_ohm_per_km": value for k, z in (("aa", aa), ("bb", bb), ("cc", cc), ("ab", ab), ("bc", bc), ("ca", ac)) for part, value in (("r", z.real), ("x", z.imag))}


def feeder(group, neutrals, star):
    """12.47 kV source, 2000 ft of line, 6 MVA to 4.16 kV with 1 % and 6 %, 2500 ft of line and the load."""
    place = {"grid_id": "g", "phase_technology": "ABC", "usage": "busbar"}
    line = {"model": "direct", "r_ohm_per_km": 9, "x_ohm_per_km": 9}  # the matrix takes the place of these
    loads = [load(f"L{p}", mw, mw * math.tan(math.acos(cos)), at="4") for p, (mw, cos) in zip("abc", LOADS, strict=True)]
    model = {"schema_version": "1.1.0", "network_id": "ieee4", "base_mva": 6, "types": {}, "grids": [{"id": "g", "name": "g", "frequency_hz": 60}], **{k: [] for k in KINDS},
             "terminals": [place | {"id": t, "name": t, "nominal_kv": kv} for t, kv in (("1", 12.47), ("2", 12.47), ("3", 4.16), ("4", 4.16))],
             "external_grids": [{"id": "Q", "name": "Q", "bus": {"terminal": "1"}, "control": "slack", "v_setpoint_pu": 1, "s_sc_max_mva": 1e8, "rx_max": 0.1, "x2x1_max": 1, "x0x1_max": 1, "r0x0_max": 0.1}],
             "lines": [line | {"id": "A", "name": "A", "from": {"terminal": "1"}, "to": {"terminal": "2"}, "length_km": 2000 * FOOT}, line | {"id": "B", "name": "B", "from": {"terminal": "3"}, "to": {"terminal": "4"}, "length_km": 2500 * FOOT}],
             "transformers_2w": [{"id": "T", "name": "T", "hv": {"terminal": "2"}, "lv": {"terminal": "3"}, "model": "direct", "sn_mva": 6, "vn_hv_kv": 12.47, "vn_lv_kv": 4.16, "r_pu": 0.01, "x_pu": 0.06,
                                  "uk0_percent": 100 * math.hypot(0.01, 0.06), "ur0_percent": 1, "vector_group": group, **neutrals}],
             "loads": loads}
    shares = ((100, 0, 0), (0, 100, 0), (0, 0, 100))
    return model, [(row["id"], "star" if star else "delta", s) for row, s in zip(loads, shares, strict=True)]


SOLID = {"earthing": "solid"}


@pytest.mark.parametrize("group,neutrals,wires,star,expected", [
    ("YNyn0", {"neutral_hv": SOLID, "neutral_lv": SOLID}, (FOUR_WIRE, FOUR_WIRE), True, ((7164, 7110, 7082), (2305, 2255, 2203), (2175, 1930, 1833))),
    ("Dyn1", {"neutral_lv": SOLID}, (THREE_WIRE, FOUR_WIRE), True, ((12350, 12314, 12333), (2290, 2261, 2214), (2157, 1936, 1849))),
    ("Yd1", {}, (FOUR_WIRE, THREE_WIRE), False, ((7113, 7144, 7111), (3896, 3972, 3875), (3425, 3646, 3298))),
    ("Dd0", {}, (THREE_WIRE, THREE_WIRE), False, ((12341, 12370, 12302), (3902, 3972, 3871), (3431, 3647, 3294))),
], ids=["star-star", "delta-star", "star-delta", "delta-delta"])
def test_ieee_four_node_feeder(group, neutrals, wires, star, expected):
    model, loads = feeder(group, neutrals, star)
    result, volts, _ = solve(model, command(loads, untransposed_lines=[matrix("A", wires[0], MILE), matrix("B", wires[1], MILE)]))
    seen = phases(result)
    for node, printed in zip("234", expected, strict=True):
        v = seen[node] * {"2": 12470, "3": 4160, "4": 4160}[node] / math.sqrt(3)
        # Delta systems are printed phase to phase, a to b, b to c and c to a.
        own = v if printed[0] < 3000 or 7000 < printed[0] < 8000 else v - np.roll(v, -1)
        np.testing.assert_allclose(np.abs(own), printed, rtol=5e-4, err_msg=f"node {node}")


def phases(result):
    table = next(t for t in result["tables"] if t["title"] == "Phase voltages with their angles")
    return {r["cells"][0]: np.array([r["cells"][1 + 2 * k] * np.exp(1j * math.radians(r["cells"][2 + 2 * k])) for k in range(3)]) for r in table["rows"]}


def test_a_matrix_with_equal_phases_is_the_ordinary_line():
    model = network()
    model["loads"] = [load("one", 0.05, 0.02), load("two", 0.1, 0.05)]
    loads = [("one", "star", (100, 0, 0)), ("two", "star", (20, 30, 50))]
    _, plain, first = solve(model, command(loads))
    own, mutual = (complex(0.48, 0.3) + 2 * complex(0.12, 0.08)) / 3, (complex(0.48, 0.3) - complex(0.12, 0.08)) / 3
    _, same, second = solve(model, command(loads, untransposed_lines=[matrix("K", (own, mutual, mutual, own, mutual, own))]))
    for name in plain:
        assert same[name] == pytest.approx(plain[name], rel=1e-7, abs=1e-7)
    assert second["K", "to"] == pytest.approx(first["K", "to"], rel=1e-6, abs=1e-5)


def test_voltage_drop_of_each_phase_by_hand():
    """V_from - V_to = Z I, phase by phase, with the currents and voltages of the result."""
    model = network()
    model["loads"] = [load("one", 0.06, 0.02), load("two", 0.09, 0.05)]
    z = (0.2 + 0.3j, 0.05 + 0.12j, 0.04 + 0.1j, 0.22 + 0.28j, 0.06 + 0.14j, 0.21 + 0.31j)
    result, _, currents = solve(model, command([("one", "star", (100, 0, 0)), ("two", "star", (0, 60, 40))], untransposed_lines=[matrix("K", z)]))
    seen = phases(result)
    aa, ab, ac, bb, bc, cc = z
    drop = (seen["B"] - seen["C"]) * 400 / math.sqrt(3)
    current = np.linalg.solve(0.15 * np.array([[aa, ab, ac], [ab, bb, bc], [ac, bc, cc]]), drop)
    np.testing.assert_allclose(np.abs(current), currents["K", "from"][:3], rtol=1e-5)
    assert abs(current.sum()) == pytest.approx(currents["K", "from"][3], rel=1e-5)


def test_an_untransposed_line_unbalances_a_balanced_load_even_without_earth():
    """Isolated network: no current returns through earth, but the unequal phases still show."""
    model = network("Yd11")
    model["transformers_2w"][0].pop("neutral_lv")
    model["loads"] = [load("all", 0.2, 0.1)]
    result, volts, currents = solve(model, command([], untransposed_lines=[matrix("K", (0.2 + 0.4j, 0.05 + 0.2j, 0.05 + 0.1j, 0.2 + 0.4j, 0.05 + 0.2j, 0.2 + 0.4j))]))
    assert volts["C"][3] > 0.05 and currents["K", "from"][3] == pytest.approx(0, abs=1e-3)


def test_twin_lines_and_bad_matrices():
    model = network()
    model["loads"] = [load("one", 0.05, 0.02)]
    z = (0.2 + 0.3j, 0.05 + 0.12j, 0.04 + 0.1j, 0.22 + 0.28j, 0.06 + 0.14j, 0.21 + 0.31j)
    loads = [("one", "star", (100, 0, 0))]
    _, single, _ = solve(model, command(loads, untransposed_lines=[matrix("K", tuple(v / 2 for v in z))]))
    model["lines"][0]["parallel"] = 2
    _, twin, _ = solve(model, command(loads, untransposed_lines=[matrix("K", z)]))
    assert twin["C"] == pytest.approx(single["C"], rel=1e-7, abs=1e-7)
    row = matrix("K", z)
    assert any("must be smaller" in d.message for d in validate_plant_command(command(loads, untransposed_lines=[row | {"x_ab_ohm_per_km": 0.5}]), model))
    assert any("twice" in d.message for d in validate_plant_command(command(loads, untransposed_lines=[row, row]), model))
    assert any("Unknown line" in d.message for d in validate_plant_command(command(loads, untransposed_lines=[row | {"line_id": "ghost"}]), model))


@pytest.mark.parametrize("own,mutual,word", [
    (0.2 + 0.4j, 0.05 - 0.2j, "magnetic field"),  # reactances singular: three equal currents would need no field
    (0.4j, -0.2j, "magnetic field"),  # the whole matrix is singular, its inverse does not exist
    (0.2 + 0.4j, 0.05 - 0.2000001j, "magnetic field"),  # not singular, but no line
    (0.4j, -0.19999999j, "magnetic field"),  # an inverse exists on paper, without a correct digit left
    (0.01 + 0.4j, 0.05 + 0.1j, "power instead of losses"),
])
def test_a_matrix_that_no_line_can_have_is_refused_by_name(own, mutual, word):
    """Each passes the check pair by pair in the command, so only the matrix as a whole shows the mistake."""
    model = network()
    model["loads"] = [load("one", 0.05, 0.02)]
    order = command([("one", "star", (100, 0, 0))], untransposed_lines=[matrix("K", (own, mutual, mutual, own, mutual, own))])
    assert validate_plant_command(order, model) == []
    result, notes = run_plant_study(model, order)
    assert result is None and [(d.code, d.element_ref["element_id"]) for d in notes] == [("LINE_MATRIX", "K")]
    assert word in notes[0].message


def test_matrices_with_unequal_phases_that_a_line_can_have_are_accepted():
    model = network()
    model["loads"] = [load("one", 0.05, 0.02)]
    for z in (FOUR_WIRE, THREE_WIRE):
        assert solve(model, command([("one", "star", (100, 0, 0))], untransposed_lines=[matrix("K", z, MILE)]))


@pytest.mark.parametrize("scale", [1e-3, 1.0, 1e3])
def test_resistance_passivity_is_independent_of_reactance_scale(scale):
    model = network()
    model["loads"] = [load("one", 0.05, 0.02)]
    # Negative resistance modes are large relative to R, even though tiny relative to X.
    own, mutual = scale * (1e-8 + 1j), scale * (5e-7 + 0.1j)
    order = command([("one", "star", (100, 0, 0))], untransposed_lines=[matrix("K", (own, mutual, mutual, own, mutual, own))])
    assert validate_plant_command(order, model) == []
    result, notes = run_plant_study(model, order)
    assert result is None and [(d.code, d.element_ref["element_id"]) for d in notes] == [("LINE_MATRIX", "K")]
    assert "power instead of losses" in notes[0].message


def test_positive_semidefinite_resistance_with_zero_modes_is_accepted():
    from qe_power.native.unbalanced import _not_a_line

    # All-ones R has two exact zero eigenvalues; floating-point eigensolvers may return tiny negative values.
    z = np.full((3, 3), 0.001 + 0.1j)
    np.fill_diagonal(z, 0.001 + 1j)
    assert _not_a_line(z) == ""
