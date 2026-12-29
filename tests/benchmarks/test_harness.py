import pytest
from harness import compare, timed


def test_perturbed_reference_rejected():
    # Independent synthetic expected values exercise the comparator, not a solver.
    reference = {"n1": {"voltage_pu": 1.0, "angle_degree": 0.0},
                 "branch": {"p_mw": 1.0, "q_mvar": .2}}
    tolerance = {"voltage_pu": 1e-8, "angle_degree": 1e-6, "p_mw": 1e-6, "q_mvar": 1e-6}
    assert compare(reference, reference, tolerance).passed
    actual = {**reference, "n1": {"voltage_pu": 1.01, "angle_degree": 0.0}}
    assert not compare(actual, reference, tolerance).passed
    with pytest.raises(ValueError):
        compare({}, reference, tolerance)


def test_raw_timings():
    values, durations = timed(lambda: "test", 3)
    assert values == ["test"] * 3
    assert len(durations) == 3 and all(t >= 0 for t in durations)
