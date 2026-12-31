"""Numbers that no network can hold are refused with their place, in every format (WP-3.62)."""
import random
import re

import pytest
from qe_core.power import validate_network_v1
from qe_power.io import import_network
from test_dgs import cubicles, file
from test_psse import BUSES, GEN, raw

# The limits of a machine may be infinite in MATPOWER, so Inf is allowed there.
MATPOWER = """function mpc = small
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
 1 3 0 0 0 0 1 1.0 0 110 1 1.1 0.9;
 2 1 5 1 0 0 1 1.0 0 110 1 1.1 0.9;
];
mpc.gen = [ 1 0 0 Inf -Inf 1.0 100 1 200 0; ];
mpc.branch = [ 1 2 0.01 0.1 0.02 0 0 0 0 0 1 -360 360; ];
"""
FILES = {"case.m": MATPOWER, "case.raw": raw(bus=BUSES, gen=GEN), "case.dgs": file(cubicles(("10", 0, "20")))}


def test_the_undamaged_files_are_read():
    for name, text in FILES.items():
        assert import_network(name, text).value is not None, name


def refused(name, text):
    outcome = import_network(name, text)
    assert outcome.value is None
    return outcome.diagnostics[0].message


@pytest.mark.parametrize("value", ["1e400", "Inf"])
def test_a_bus_number_without_an_end(value):
    assert "whole number" in refused("case.m", MATPOWER.replace(" 2 1 5", f" {value} 1 5"))
    assert "whole number" in refused("case.m", MATPOWER.replace("[ 1 2 0.01", f"[ 1 {value} 0.01"))
    assert "line 4" in refused("case.raw", raw(bus=[BUSES[0].replace("1,", f"{value},", 1)], gen=GEN))


@pytest.mark.parametrize("value", ["1e400", "NaN", "-inf"])
def test_fields_must_be_finite(value):
    assert "field 3" in refused("case.raw", raw(bus=[BUSES[0].replace("110.0", value)], gen=GEN))
    assert "snss" in refused("case.dgs", FILES["case.dgs"].replace(";2000;", f";{value};"))


@pytest.mark.parametrize("seed", range(150))
def test_one_damaged_number_gives_a_sound_network_or_a_reason(seed):
    rng = random.Random(seed)
    name = rng.choice(sorted(FILES))
    spot = rng.choice(list(re.finditer(r"-?\d+\.?\d*", FILES[name])))
    text = FILES[name][:spot.start()] + rng.choice(["nan", "inf", "1e400", "1e308", "-1", "0", "", "x", "1e-320", "99999999999999999999", "1.5"]) + FILES[name][spot.end():]
    outcome = import_network(name, text)
    assert outcome.diagnostics if outcome.value is None else validate_network_v1(outcome.value) == []
