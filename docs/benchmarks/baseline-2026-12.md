# Baseline of the load flow engines, December 2026

WP-3.2. Every method on every public case, from a flat start to a mismatch of 1e-7 MVA. Regenerate it with

    uv run python tests/benchmarks/baseline.py

The columns voltage to Q give the largest difference from the reference anywhere in the network. The reference is pandapower, solved to
1e-10 MVA by its own code; for two-nodes it is the closed formula written out in the script. `uv run pytest
tests/benchmarks/test_baseline.py` checks the same in CI, and moves one reference voltage by 1e-6 pu to prove that an error is noticed.

| Case | Method | Status | Iterations | Voltage, pu | Angle, deg | P, MW | Q, Mvar | First run, ms | Next runs, ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| two-nodes | newton raphson | converged | 3 | 5e-11 | 1e-09 |  |  | 8 | 6 |
| two-nodes | gauss seidel | converged | 33 | 4e-11 | 5e-09 |  |  | 3 | 3 |
| two-nodes | fast decoupled xb | converged | 7 | 2e-12 | 9e-10 |  |  | 3 | 3 |
| two-nodes | fast decoupled bx | converged | 7 | 1e-12 | 5e-11 |  |  | 3 | 3 |
| case9 | newton raphson | converged | 4 | 4e-15 | 2e-13 | 4e-12 | 4e-12 | 14 | 13 |
| case9 | gauss seidel | converged | 71 | 1e-11 | 2e-08 | 2e-07 | 3e-08 | 12 | 11 |
| case9 | fast decoupled xb | converged | 9 | 8e-12 | 7e-10 | 8e-09 | 6e-09 | 8 | 6 |
| case9 | fast decoupled bx | converged | 8 | 4e-11 | 2e-09 | 2e-08 | 3e-08 | 8 | 7 |
| case9 | dc | converged | 1 |  | 0e+00 | 4e-14 |  | 5 | 5 |
| case14 | newton raphson | converged | 4 | 7e-16 | 0e+00 | 3e-13 | 3e-13 | 19 | 19 |
| case14 | gauss seidel | converged | 95 | 4e-11 | 2e-08 | 2e-07 | 9e-08 | 18 | 22 |
| case14 | fast decoupled xb | converged | 9 | 1e-12 | 2e-09 | 3e-08 | 1e-08 | 10 | 9 |
| case14 | fast decoupled bx | converged | 11 | 2e-11 | 6e-09 | 4e-08 | 2e-08 | 11 | 10 |
| case14 | dc | converged | 1 |  | 3e-14 | 9e-14 |  | 10 | 9 |
| case30 | newton raphson | converged | 3 | 9e-11 | 1e-08 | 9e-08 | 3e-08 | 19 | 16 |
| case30 | gauss seidel | converged | 298 | 3e-11 | 4e-08 | 3e-07 | 9e-08 | 68 | 88 |
| case30 | fast decoupled xb | converged | 12 | 1e-11 | 7e-09 | 4e-08 | 2e-08 | 15 | 15 |
| case30 | fast decoupled bx | converged | 8 | 2e-11 | 9e-09 | 5e-08 | 5e-08 | 12 | 14 |
| case30 | dc | converged | 1 |  | 0e+00 | 4e-14 |  | 15 | 15 |
| case57 | newton raphson | converged | 5 | 3e-15 | 3e-13 | 6e-13 | 1e-12 | 36 | 38 |
| case57 | gauss seidel | converged | 310 | 3e-10 | 5e-08 | 2e-07 | 7e-08 | 134 | 144 |
| case57 | fast decoupled xb | converged | 15 | 1e-10 | 1e-08 | 2e-08 | 7e-09 | 32 | 31 |
| case57 | fast decoupled bx | converged | 19 | 2e-11 | 3e-09 | 5e-08 | 2e-08 | 30 | 30 |
| case57 | dc | converged | 1 |  | 0e+00 | 1e-13 |  | 25 | 25 |
| case118 | newton raphson | converged | 4 | 1e-14 | 1e-12 | 1e-11 | 2e-11 | 70 | 71 |
| case118 | gauss seidel | converged | 1199 | 1e-11 | 4e-08 | 3e-07 | 6e-08 | 1095 | 1046 |
| case118 | fast decoupled xb | converged | 12 | 7e-13 | 6e-09 | 4e-08 | 2e-08 | 62 | 57 |
| case118 | fast decoupled bx | converged | 10 | 7e-14 | 3e-10 | 1e-08 | 7e-10 | 70 | 113 |
| case118 | dc | converged | 1 |  | 1e-13 | 3e-12 |  | 47 | 53 |
| dyn5 | newton raphson | converged | 3 | 2e-12 | 5e-11 | 3e-11 | 5e-11 | 11 | 9 |
| dyn5 | gauss seidel | converged | 27 | 1e-10 | 9e-09 | 4e-08 | 6e-08 | 5 | 4 |
| dyn5 | fast decoupled xb | converged | 21 | 8e-11 | 3e-08 | 6e-08 | 1e-09 | 5 | 4 |
| dyn5 | fast decoupled bx | converged | 35 | 7e-11 | 2e-08 | 6e-08 | 1e-08 | 8 | 6 |
| dyn5 | dc | converged | 1 |  | 0e+00 | 9e-15 |  | 5 | 4 |

case118: reading the network into arrays 2 ms; peak memory of a Newton run 0.7 MB (Python and NumPy objects)

Machine: x86_64, Linux, Python 3.13.18, numpy 2.4.6, scipy 1.18.1, pandapower 3.5.6, qe-power 0.1.0

## What to read from it

- Newton-Raphson needs three to five iterations, whether the network has 9 or 118 buses. Near the solution the error squares itself.
- Gauss-Seidel passes on news from bus to bus, so its iterations grow with the network: 71 at 9 buses, about 1,200 at 118.
- Fast decoupled assumes that x is much larger than r. The authored feeder dyn5 breaks that rule, and the BX form needs 35 iterations there. With the
  default limit of 25 it reports that it did not converge.
- Times are of one shared machine, for reading and solving and preparing the result. They are no promise. Memory of worker processes and
  networks above 118 buses are not measured yet.

The networks are not stored here. They come from pandapower when the script runs, because the licence of the MATPOWER case files is
separate from that of the program.
