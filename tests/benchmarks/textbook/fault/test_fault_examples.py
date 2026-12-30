"""Short circuits against worked examples (WP-3.29). The data stay in the private library; without it these tests skip."""
import math

import pytest
from printed_answers import check
from private_fixtures import load_private_fixture
from qe_power.native.fault import run_short_circuit


def reader(network, result):
    """Currents of the result in per unit of the base at the terminal where they flow."""
    kv, faults = {t["id"]: t["nominal_kv"] for t in network["terminals"]}, {f["terminal_id"]: f for f in result["faults"]}
    base = {name: network["base_mva"] / math.sqrt(3) / level for name, level in kv.items()}
    ends = {(row["id"], side): row[side]["terminal"] for kind in ("lines", "transformers_2w") for row in network[kind] for side in ("from", "to", "hv", "lv") if side in row}

    def read(path):
        name, what, *rest = path
        fault = faults[name]
        if what == "ik":
            return fault["ik_ka"] / base[name]
        if what == "phase":
            return fault["currents"][rest[0]]["magnitude"] / base[name]
        if what == "sequence":
            return fault["sequence_currents"][rest[0]]["magnitude"] / base[name]
        if what == "z":
            return fault[rest[0]]["x_ohm"] * network["base_mva"] / kv[name] ** 2
        if what in ("own", "voltages", "voltage"):
            place = name if what == "own" else rest[0]
            phase = "va_pu" if what == "voltage" else rest[-1]
            return next(v for v in fault["remaining_voltages"] if v["terminal_id"] == place)[phase]
        element, side, *phase = rest
        if element == "source":
            row = next(s for s in fault["sources"] if s["element_id"] == side)
            return row["currents"][phase[0] if phase else "i_a"]["magnitude"] / base[row["terminal_id"]]
        row = next(c for c in fault["contributions"] if c["element_id"] == element and ends[c["element_id"], c["side"]] == name)
        return row["currents"]["i_a"]["magnitude"] / base[name]
    return read


@pytest.mark.parametrize("example", ["glover-7-5", "glover-9-1", "grainger-12-2", "grainger-12-3", "kasikci-9"])
def test_printed_fault_currents_and_voltages(example):
    fixture = load_private_fixture(f"{example}.json")
    for case in fixture.get("cases", [{"expected": fixture.get("expected")}]):
        command = fixture["command"] | ({"fault_type": case["fault_type"]} if "fault_type" in case else {}) | ({"terminal_ids": [case["terminal"]]} if "terminal" in case else {})
        result, problems = run_short_circuit(fixture["network"], command)
        assert result is not None and result["status"] == "completed", f"{example}: {[p.message for p in problems]}"
        read = reader(fixture["network"], result)
        check(f"{example}, {command['fault_type']}", case["expected"], read)
        check(f"{example}, last digit", [v | {"half": 2 * v["half"]} for v in fixture.get("one_digit_off", [])], read)
