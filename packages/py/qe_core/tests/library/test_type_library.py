"""The shipped type libraries: sourced, valid as network types, and converted the right way (WP-3.42)."""
import copy
import json
import math

import pytest
from qe_core.library import libraries, library_root, type_for, validate_library

MINE, STANDARD = libraries()["us-mine-cables"], libraries()["standard-types"]
FEET = 3.280839895  # thousand feet to kilometres


def entry(library, name):
    return next(t for t in library["types"] if t["name"] == name)


def test_every_file_has_a_source_a_licence_and_only_known_fields():
    for library in libraries().values():
        assert validate_library(library) == []
        assert library["source"] and library["license"]
        assert all(t["source"] for t in library["types"])
    assert "BSD 3-Clause License" in (library_root() / "NOTICE.md").read_text(encoding="utf-8")
    assert len(MINE["types"]) > 150 and len(STANDARD["types"]) > 60


# Read again on the page images, one size of every column: R at 90 degC and X at 60 Hz in ohm per 1000 ft, amperes.
@pytest.mark.parametrize("name,r90,x60,amps", [
    ("G-GC 2 kV, 1/0 AWG, copper", 0.134, 0.029, 186), ("SHD-GC 2 kV, 6 AWG, copper", 0.552, 0.038, 93), ("SHD-GC 5 kV, 2 AWG, copper", 0.218, 0.038, 159), ("SHD-GC 8 kV, 4/0 AWG, copper", 0.068, 0.034, 321),
    ("SHD-GC 15 kV, 250 kcmil, copper", 0.057, 0.036, 359), ("SHD-GC 25 kV, 1 AWG, copper", 0.173, 0.046, 191), ("SHD-GC 25 kV, 1000 kcmil, copper", 0.015, 0.032, None),
    ("MP-GC 5 kV, 500 kcmil, copper", 0.027, 0.028, 536), ("MP-GC 8 kV, 3/0 AWG, copper", 0.080, 0.033, 279), ("MP-GC 15 kV, 2 AWG, copper", 0.201, 0.042, 164)])
def test_mine_cables_give_the_printed_values_back(name, r90, x60, amps):
    data = entry(MINE, name)["data"]
    assert data["r_ohm_per_km"] * (1 + 0.004 * 70) / FEET == pytest.approx(r90, abs=5e-6)
    assert data["x_ohm_per_km"] / FEET == pytest.approx(x60, abs=5e-6)
    assert data["operating_temperature_celsius"] == 90 and data.get("max_current_ka") == (None if amps is None else amps / 1000)


def area_mm2(size):
    """American wire gauge: 0.127 mm x 92^((36 - n) / 39) in diameter; kcmil is a thousand circular mils."""
    if size.endswith("kcmil"):
        return float(size.split()[0]) * 0.506707
    text = size.split()[0]
    gauge = 1 - int(text.split("/")[0]) if "/" in text else int(text)
    return math.pi / 4 * (0.127 * 92 ** ((36 - gauge) / 39)) ** 2


def test_mine_cable_resistance_follows_from_the_copper_in_them():
    """An error of one digit in a table would break this: R times area is the resistivity of copper, about 17 to 21 ohm mm2 / km."""
    for t in MINE["types"]:
        cross = area_mm2(t["name"].split(", ")[1])
        assert 16.5 < t["data"]["r_ohm_per_km"] * cross < 22.5, t["name"]


def test_reactance_falls_with_size_and_rises_with_insulation():
    families = {}
    for t in MINE["types"]:
        family, size, _ = t["name"].split(", ")
        families.setdefault(family, []).append((area_mm2(size), t["data"]["x_ohm_per_km"], t["data"].get("max_current_ka")))
    for name, rows in families.items():
        rows.sort()
        # The source marks one step up at size 1 of G-GC, and prints another at 250 kcmil, both from thicker insulation.
        assert all(b[1] <= a[1] + 0.0034 for a, b in zip(rows, rows[1:], strict=False)), name
        amps = [r[2] for r in rows if r[2]]
        assert amps == sorted(amps), name
    for low, high in (("SHD-GC 2 kV", "SHD-GC 5 kV"), ("SHD-GC 5 kV", "SHD-GC 8 kV"), ("SHD-GC 8 kV", "SHD-GC 15 kV"), ("SHD-GC 15 kV", "SHD-GC 25 kV"), ("MP-GC 5 kV", "MP-GC 8 kV"), ("MP-GC 8 kV", "MP-GC 15 kV")):
        below = {round(a, 3): x for a, x, _ in families[low]}
        assert all(x >= below[round(a, 3)] for a, x, _ in families[high] if round(a, 3) in below), high


def test_only_reactance_and_susceptance_follow_the_frequency():
    cable = entry(MINE, "SHD-GC 8 kV, 4/0 AWG, copper")
    row = type_for(MINE, cable, 50)
    assert row["x_ohm_per_km"] == pytest.approx(cable["data"]["x_ohm_per_km"] * 5 / 6)
    assert row["r_ohm_per_km"] == cable["data"]["r_ohm_per_km"] and row["max_current_ka"] == 0.321
    assert "from 60 to 50 Hz" in row["description"] and "Table 8.14" in row["description"]
    assert "converted" not in type_for(MINE, cable, 60)["description"].lower()
    line = entry(STANDARD, "NAYY 4x50 SE")
    assert type_for(STANDARD, line, 60)["b_us_per_km"] == pytest.approx(1.2 * line["data"]["b_us_per_km"])
    transformer = entry(STANDARD, "25 MVA 110/20 kV")
    assert type_for(STANDARD, transformer, 60)["uk_percent"] == transformer["data"]["uk_percent"]
    assert "Hz" not in type_for(STANDARD, transformer, 60)["description"].split("losses")[-1]


@pytest.mark.parametrize("change,code", [
    (lambda lib: lib["types"][0].pop("source"), "SCHEMA_INVALID"), (lambda lib: lib["types"][0]["data"].update(colour="red"), "SCHEMA_INVALID"),
    (lambda lib: lib["types"][1].update(id=lib["types"][0]["id"]), "DUPLICATE_ID"), (lambda lib: lib.pop("license"), "SCHEMA_INVALID")])
def test_a_library_that_breaks_a_rule_is_not_loaded(change, code, tmp_path):
    broken = copy.deepcopy(MINE)
    change(broken)
    assert code in [d.code for d in validate_library(broken)]
    (tmp_path / "broken.json").write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ValueError, match="broken.json"):
        libraries(tmp_path)
