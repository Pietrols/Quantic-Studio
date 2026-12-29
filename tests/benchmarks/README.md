# Power benchmark harness candidate
The comparator accepts named, independently supplied reference rows and
quantity tolerances. It rejects missing IDs, missing or non-finite expected
quantities, and reports maximum errors. The timing helper retains raw samples.
The private fixture loader uses QE_REFERENCES and never prints reference values.
Reference case licensing, stored independently generated solutions, solver
registration, process peak memory, hardware metadata and case coverage remain
open acceptance work. No benchmark capacity or reference-product parity is claimed.

## Worked examples

`textbook/` compares load flow and fault currents with printed examples (WP-3.19, WP-3.29). The fixtures are JSON files with a
network v1, the printed answers and their printed precision, in `fixtures/textbook/` of the private library. Results are in
`docs/benchmarks/`.
