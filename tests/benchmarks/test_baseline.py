"""The benchmark table as a test: every method on every public case, and proof that a wrong reference is noticed (WP-3.2)."""
import pytest
from baseline import CASES, METHODS, run


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("case", ["two-nodes", *CASES])
def test_method_stays_within_its_tolerance(case, method):
    if case == "two-nodes" and method == "dc":
        pytest.skip("The hand calculation has no DC form")
    row = run(case, method, repetitions=1)
    assert row.passed, f"{case}, {method}: {row.status}, {row.error}"


def test_a_perturbed_reference_is_noticed():
    assert run("case9", "ac_newton_raphson", 1).passed
    assert not run("case9", "ac_newton_raphson", 1, shift=1e-6).passed
