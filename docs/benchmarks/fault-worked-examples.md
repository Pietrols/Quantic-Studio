# Short-circuit worked examples

WP-3.29. The tests are in `tests/benchmarks/textbook/fault/`. As for load flow, the data stay in the private library.

## Results of 30 December 2026

Error is in units of half the last printed digit.

| Example | Fault | Values compared | Largest error |
| --- | --- | --- | --- |
| Glover 7.5, five buses, a fault at each | three-phase | 41 currents, contributions and voltages | 0.93 |
| Glover 9.2 | three-phase | 1 | 0.62 |
| Glover 9.3 | phase to earth | 5 | 0.20 |
| Glover 9.4 | phase to phase | 2 | 0.58 |
| Glover 9.5 | two phases to earth, with contributions | 9 | 0.28 |
| Grainger 12.2 | phase to earth | 7 | 0.60 |
| Grainger 12.3 | phase to phase, voltages behind a star-delta transformer | 6 | 0.57 |
| Grainger 12.4 | two phases to earth | 6 | 0.99 |
| Kasikci, example 9: meshed 50 kV network of seven lines | three-phase, impedance at the fault | 1 | 0.77 of 0.01 ohm |

Grainger calculates with impedances rounded to four decimals. Where a current comes from them, half a digit means half a digit of the
impedance.

## Where book and program differ

- In the voltage table of Glover 7.5, rows and columns are exchanged. The book's own bus impedance matrix, two pages earlier, gives our
  values.
- One voltage of that table is one unit off in the last digit; it looks cut off, not rounded.
- In Grainger 12.2 the zero-sequence current of a machine is the voltage over X0 alone. The network of the same example has three
  times the neutral reactance in that branch. We compare everything up to that line and not the phase current after it.

## IEC 60909

Seven machines from Das (2002) were compared by hand; `docs/learning/iec-60909-native.md` lists the deviations and their reasons. The ten-bus plant of a
commercial program is there too.

## Transient stability

`tests/benchmarks/textbook/test_stability_examples.py`, Kundur examples 12.3 to 12.5 and 13.2: 14 sets of eigenvalues of one machine on
a grid, from the field winding alone to dampers, regulator and stabiliser, and six simulated faults. In 13 sets the eigenvalues agree
in every printed digit but one value; in the set with the highest stabiliser gain five values are one unit off. All six faults end as printed, and in the same swing. The comparison of eigenvalues
treats small changes of saturation as the book does; `docs/learning/transient-stability.md` explains the difference.
