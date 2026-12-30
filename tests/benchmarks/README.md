# Power benchmarks
The comparator accepts named, independently supplied reference rows and
quantity tolerances. It rejects missing IDs, missing or non-finite expected
quantities, and reports maximum errors. The timing helper retains raw samples.
The private fixture loader uses QE_REFERENCES and never prints reference values.
`baseline.py` runs every load flow method on every public case; the table is in `docs/benchmarks/baseline-2026-12.md`. Memory of
worker processes and networks above 118 buses are open. No capacity or parity with other products is claimed.

## Worked examples

`textbook/` compares load flow and fault currents with printed examples (WP-3.19, WP-3.29). The fixtures are JSON files with a
network v1, the printed answers and their printed precision, in `fixtures/textbook/` of the private library. Results are in
`docs/benchmarks/`.
