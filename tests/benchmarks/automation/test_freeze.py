"""quantic-st-0.1 behaves as stored, and the stored cases reach every part of the language (WP-5.00)."""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import pytest
import qe_plc
from freeze import STORE, STUDIES, current, differences, dumps
from freeze_cases import CASES, FAULTS, RUNS
from qe_plc.lexer import tokenize
from qe_plc.parser import BLOCKS, ELEMENTARY, _Parser

SOURCES = Path(qe_plc.__file__).parent


@pytest.fixture(scope="module")
def stored():
    return json.loads(STORE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def now():
    return json.loads(json.dumps(current()))


def test_behaviour_is_the_stored_one(stored, now):
    assert differences(stored, now) == []
    assert STORE.read_text(encoding="utf-8") == dumps(now)


def test_every_case_has_its_own_name_and_a_meaningful_result(stored):
    assert len({case.name for case in CASES}) == len(CASES) == len(stored["cases"])
    assert stored["studies"].keys() == STUDIES.keys()
    assert all(stored["cases"][case.name]["status"] == "success" and stored["cases"][case.name]["scans"] for case in RUNS)
    assert all(stored["cases"][case.name]["status"] == "failed" for case in FAULTS)


def test_every_diagnostic_code_of_the_engine_is_raised(stored):
    written = set()
    for path in SOURCES.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "PlcError":
                assert isinstance(node.args[0], ast.Constant), f"{path.name}:{node.lineno}"
                written.add(node.args[0].value)
            if isinstance(node, ast.Dict):
                written |= {value.value for key, value in zip(node.keys, node.values)
                            if isinstance(key, ast.Constant) and key.value == "code" and isinstance(value, ast.Constant)}
    assert len(written) > 15
    assert {code for case in stored["cases"].values() for code, _ in case["faults"]} == written


def test_every_operator_type_and_block_runs():
    tokens = [token for case in RUNS for token in tokenize(case.source)]
    used = {token.text for token in tokens if token.kind in ("OP", "KEYWORD")}
    assert {op for level in _Parser.LEVELS for op in level} | {"**", "NOT"} <= used
    assert ELEMENTARY | BLOCKS.keys() <= used
    assert {"IF", "ELSIF", "ELSE", "TRUE", "FALSE"} <= used


@pytest.mark.parametrize("change", [
    lambda data: data["cases"]["counters"]["scans"][3][2].update(N1=1),
    lambda data: data["cases"]["ton-preset-200"].update(working_sha256="0" * 64),
    lambda data: data["cases"]["syntax"]["faults"][0].__setitem__(1, "source:5:2"),
    lambda data: data["cases"].pop("skipped-call"),
    lambda data: data["cases"].update(extra=data["cases"]["syntax"]),
    lambda data: data["studies"]["table-fixture"].update(result_sha256="0" * 64),
    lambda data: data["studies"]["shipped-example"]["files"].update({"scan.json": "0" * 64}),
    lambda data: data.update(language="quantic-st-0.2"),
])
def test_a_change_is_noticed(stored, now, change):
    altered = copy.deepcopy(stored)
    change(altered)
    assert len(differences(altered, now)) == 1
