# Automation freeze

What `quantic-st-0.1` does today, stored before Phase 5 changes the engine (WP-5.00).

- `freeze_cases.py`: 42 authored programs. They use every operator, type, statement and block and raise every diagnostic code.
- `frozen/quantic-st-0.1.json`: their traces, and those of the two shipped CC-6 projects. One line for each scan.
- `freeze.py`: compares, or stores with `--write`. A new store needs a Changed design entry in its WP.
- `test_freeze.py`: the comparison in CI, and the proof that nothing in the language is missing from the cases.
- `test_corner_cases.py`: 13 of the cases against answers worked by hand from the language specification.

The stored traces come from the engine, so they prove that nothing changed, not that it is right. The proof of
correctness is in the handwritten tables: `test_corner_cases.py` here, and `test_function_blocks.py`,
`test_language_and_scan.py`, `test_limits_and_literals.py` and `test_scan_study.py` of `qe_plc`.
