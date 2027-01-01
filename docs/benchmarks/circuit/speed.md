# Speed of the engines

Run again with `uv run python packages/py/qe_circuit/benchmarks/speed.py`. Two cores, 31 December 2026. A time depends on the
machine; the ratio between cases does not depend on it much.

## Signal engine (batch 1)

Python 3.13.18, x86_64

| Case | Steps | Time in s | Time per step in us |
| --- | --- | --- | --- |
| 50 blocks, 48 states, rk4, 10 000 steps | 10000 | 1.83 | 183 |
| 50 blocks, 48 states, rk45 | 125 | 0.06 | 443 |
| relay loop, 10 000 events | 30000 | 4.94 | 165 |
| sampled PI loop, 10 000 samples | 10000 | 1.19 | 119 |

One step of rk4 computes the model five times, one of rk45 eight times with the look at the middle of the step. A block costs about
1 us per computation. Decision D14 stays: Python is fast enough here, and a bottleneck has to be measured before Rust is considered.

## Circuit engine (batch 3)

| Case | Steps | Time in s | Time per step in us |
| --- | --- | --- | --- |
| RC ladder, 51 nodes, 10 periods | 1016 | 0.13 | 127 |
| RC ladder, 401 nodes, 10 periods, sparse | 1015 | 1.17 | 1154 |
| one rectifier, 10 periods | 913 | 0.39 | 426 |
| 20 diodes, 20 capacitors, 10 periods | 1834 | 1.41 | 769 |

Times of one measurement vary by up to half on this machine. A linear circuit keeps its factors while the step stays the same. A nonlinear one needs three to five turns of the search per step, and
each turn computes every device in Python: about 6 us per diode.
