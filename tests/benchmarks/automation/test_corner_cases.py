"""Research gaps AG7 and AG8: the corner cases of the frozen programs, worked by hand (WP-5.00).

The rules are those of docs/specs/structured-text-subset.md, sections 5 and 6. Scans start every 100 ms. No value
here was produced by the engine. The answers of other products are not known for these cases; see
docs/research/automation/capability-register.md.
"""
from __future__ import annotations

import pytest
from freeze import run_case
from freeze_cases import CASES

T, F = True, False
BY_NAME = {case.name: case for case in CASES}

HAND = {
    # The input image is copied at 0, 100, 200 and 300. The value at 100 is TRUE; it is FALSE again from 101. The
    # pulse from 250 to 299 lies between two scans, so the program never sees it.
    "event-between-scans": {"O": [F, T, F, F]},
    # Statements run in order: A and B take the input in the same scan, C as well, D reads C before it is written.
    "dependent-assignments": {"A": [F, T, F], "B": [F, T, F], "C": [F, T, F], "D": [F, F, T]},
    # Timing starts at 0. ET = min(t, PT): PT is 300 except in the scan at 200, where it is 100.
    # min(200, 100) = 100 with Q; at 300 min(300, 300) = 300 with Q.
    "changed-preset": {"E": [0, 100, 100, 300, 300], "Q": [F, F, T, T, T]},
    # Without IN the timer reads FALSE and resets at 200; timing starts again at 300. The counter has no PV, so
    # PV = 0 and it may not count: CV stays 0 although CU rises at 0 and at 300.
    "omitted-inputs": {"E": [0, 100, 0, 0, 100], "Q": [F, F, F, F, F], "N": [0, 0, 0, 0, 0]},
    # Called at 0 and at 300 only. A block that is not called keeps its state, and its start time stays 0, so at 300
    # ET = min(300, 200) = 200: the time without calls counts.
    "skipped-call": {"E": [0, 0, 0, 200, 200], "Q": [F, F, F, T, T]},
    # The two calls of a scan are TRUE then FALSE, so each scan holds one rising edge. PV = 5 stops the count.
    "repeated-call": {"N": [1, 2, 3, 4, 5, 5], "Q": [F, F, F, F, T, T]},
    # At 0 LD wins over the rising CD: CV = PV = 3. CD is still TRUE at 100, no new edge. It rises again at 300.
    "simultaneous-load-and-edge": {"N": [3, 3, 3, 2]},
    # TON with PT = 0 follows IN, TP with PT = 0 never gives a pulse, TOF with PT = 0 follows IN.
    "ton-preset-0": {"Q": [F, T, T, T, T, F, F, T, F, T, T, T]},
    "tof-preset-0": {"Q": [F, T, T, T, T, F, F, T, F, T, T, T]},
    "tp-preset-0": {"Q": [F] * 12},
    # PT = 200. TON: on from 300 (IN since 100) and at 1100 (IN since 900). TOF: IN falls at 500, off at 700 but IN is
    # TRUE again there; falls at 800, TRUE at 900. TP: pulses from 100 and 700 last two scans. IN rises again at 900,
    # the scan in which the second pulse expires; that edge falls into a running pulse and starts nothing.
    "ton-preset-200": {"Q": [F, F, F, T, T, F, F, F, F, F, F, T]},
    "tof-preset-200": {"Q": [F, T, T, T, T, T, T, T, T, T, T, T]},
    "tp-preset-200": {"Q": [F, T, T, F, F, F, F, T, T, F, F, F]},
}


@pytest.mark.parametrize("name", HAND)
def test_corner_case_matches_the_answer_worked_by_hand(name):
    rows = run_case(BY_NAME[name])["scans"]
    for output, expected in HAND[name].items():
        assert [row[2][output] for row in rows] == expected, output
