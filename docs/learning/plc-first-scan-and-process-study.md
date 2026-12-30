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
