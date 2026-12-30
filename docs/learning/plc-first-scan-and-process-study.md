# PLC scan and process study

A scan with period h captures the input image at time k*h, evaluates the bounded
Structured Text statements sequentially, and commits the output image at time
(k+1)*h. The authored process advances after the output commit, so feedback from
the contactor is observed on the following scan. This is simulated time, not a
wall-clock scheduler or a safety-rated controller.

TON accumulates elapsed simulated time while its input remains true, with Q true
at the preset; a false input resets it. TOF delays a falling output and TP
holds its pulse until its preset. CTU increments only on a sampled rising edge,
and reset overrides counting per the declared subset.

In the motor-starter example, the coil is the conjunction of the sealed-in run
request, permissive, no stop and no overload. Every scan checks those constraints.
The authored trace and exact timer/counter choices are in
`packages/py/qe_plc/tests/test_scan_study.py` and
`docs/specs/structured-text-subset.md`. References and limitations are documented
in the latter and `docs/specs/plc-program-and-scan.md`.

The API and CLI run the same validated engine snapshot; reports describe the
execution status, reached time, input and output images, blocks, process state,
events and content hashes. No real equipment is controlled.

## Timer and counter equations

With scan start time `t`, preset `PT`, and `t0` the scan start at which the timer began:

- TON: `ET = min(t - t0, PT)` while IN is true, and `Q = (ET >= PT)`. A false IN gives `ET = 0`, `Q = FALSE`.
- TOF: Q is true while IN is true. After IN falls at `t0`, `ET = min(t - t0, PT)` and `Q = (ET < PT)`.
- TP: a rising IN at `t0` starts the pulse, `ET = min(t - t0, PT)` and `Q = (ET < PT)`, whatever IN does next.
- CTU: `CV(k) = min(CV(k-1) + 1, PV)` on a rising CU, `CV = 0` on reset, and `Q = (CV >= PV)`.

Worked example: TON with `PT = 300 ms`, a 100 ms scan and IN true from `t0 = 100 ms`. At `t = 300 ms`,
`ET = 300 - 100 = 200 ms`, so Q is false. At `t = 400 ms`, `ET = 300 ms`, so Q is true. The timer can only be
seen at scan starts, so a real 300 ms delay can appear up to one scan late.

## Numbers that do not fit

REAL is a 32-bit float with a largest value of `(2 - 2^-23) * 2^127`, about 3.4028235e38. A computer float
that overflows becomes "infinity", and infinity compares like an ordinary large number: `infinity > limit` is
simply true. In a control program that would be a trip or a permissive based on nonsense. The engine therefore
stops with `REAL_RANGE` as soon as a literal is outside REAL or a calculation has no finite result.

TIME literals are added as exact fractions. In floating point, `1.001 * 1000 = 1000.9999999999999`, so the
valid literal `T#1.001s` used to be refused as "not a whole millisecond".

## Declared limits

The engine walks a program recursively, so depth needs a limit. These are choices of the subset, not values
from a standard. A program beyond one of them gets a diagnostic with its line and column, never a crash.

| Limit | Value | Diagnostic |
| --- | --- | --- |
| IF statements inside one another | 64 | `NESTING_LIMIT` |
| Parentheses and unary operators inside one another | 40 | `NESTING_LIMIT` |
| Operators that depend on one another in one expression | 199 | `EXPRESSION_LIMIT` |
| Digits in a whole number, characters in one part of a TIME literal | 38 | `LITERAL_LENGTH` |
| Scans in one run | 100000 | `RUN_LIMIT` |

The API also stops any study after its configured time (120 s by default) with `STUDY_TIMEOUT`.

## Reading the report

The Scan timeline shows the images and states of every scan. The Working table shows each executed statement
with its expression and value, for the first scan and every scan that changed an output, a block or the process.
