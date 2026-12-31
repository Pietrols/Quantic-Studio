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

## Converters and machines (batch 4)

| Case | Steps | Time in s | Time per step in us |
| --- | --- | --- | --- |
| buck converter, 500 switching periods | 7632 | 4.15 | 544 |
| the same, averaged | 311 | 0.09 | 279 |
| induction machine, 40 periods of the mains | 1779 | 1.24 | 700 |

One switching period costs about 15 steps, two of them only to restart after each edge. An event is found with four trial steps on average; the first version needed 28, because its bracket closed from one side only.
The search now also accepts an answer when one more solution with the slopes at hand moves next to nothing, which saves a matrix per step.

## Logic and firmware (batch 5)

| Case | Time in s | Speed |
| --- | --- | --- |
| 20 counters of 8 bits, 1000 clock periods | 0.17 | 5,800 clock periods per second |
| ATmega328P alone, waiting loops, 1 s | 1.34 | 11.9 million clock cycles per second |
| ATmega328P alone, arithmetic, 1 s | 1.41 | 11.3 million clock cycles per second |
| the same chip with one pin observed, 0.1 s | 0.29 | 5.5 million clock cycles per second |
| voltage regulator in firmware with its circuit, 25 ms | 4.14 | 97 thousand clock cycles per second |

A real chip at 16 MHz is 1.4 times faster than the chip alone. The first run of a piece of program includes its translation, which counts most in short runs. With a circuit, the circuit decides: every edge of a pulse
costs it about 15 steps, and the example has 390 pulses.
