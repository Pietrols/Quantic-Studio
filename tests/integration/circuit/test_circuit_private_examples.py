"""The guard of the private tests: a failure shows no value, whatever goes wrong."""
import importlib
import inspect
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

INSIDE = """
import sys
sys.path.insert(0, {here!r})
from private_examples import Differs, agree, near, private

BOOK = {{"x": 987.654, "half": {{"x": 0.5}}}}

@private
def test_differs():
    agree({{"x": 987.654 + 2}}, BOOK)

@private
def test_plain_assertion():
    print("987.654")
    assert BOOK["x"] == 1, f"got {{BOOK['x']}}"

@private
def test_exception():
    raise ValueError("987.654")

@private
def test_not_a_number():
    near("y", float("nan"), 987.654, 0.5)

@private
def test_with_a_fixture(tmp_path):
    raise Differs(f"folder {{tmp_path.name[:4]}}")

@private
def test_passes():
    agree({{"x": 987.7}}, BOOK)
"""


@pytest.mark.parametrize("options", [[], ["--showlocals", "--tb=long", "-vv", "-rA"]])
def test_a_failure_shows_no_value(tmp_path, options):
    (tmp_path / "test_inside.py").write_text(INSIDE.format(here=str(HERE)))
    run = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), *options, "test_inside.py"], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    text = run.stdout + run.stderr
    assert "5 failed, 1 passed" in text and "987" not in text and "989" not in text
    assert "folder test" in text and "x: the error is 4 times what is allowed" in text and "stopped by ValueError" in text and "stopped by AssertionError" in text


def test_every_private_test_has_the_guard():
    """Any test here whose text reads the private library must wear it, so a new one cannot forget."""
    found = 0
    for file in sorted(HERE.glob("test_*.py")):
        if file == Path(__file__) or "load_private_fixture" not in file.read_text():
            continue
        module = importlib.import_module(file.stem)
        for name, test in inspect.getmembers(module, inspect.isfunction):
            if name.startswith("test_") and ("example(" in inspect.getsource(test) or "load_private_fixture(" in inspect.getsource(test)):
                assert getattr(test, "is_private", False), f"{file.name}: {name}"
                found += 1
    assert found >= 10
