# Automation baseline, December 2026

WP-5.00, 30 December 2026. The state of the PLC suite before Phase 5 changes it.

Revision: main `26a4951`. `qe-plc` 0.1.0, language `quantic-st-0.1`, contracts CC-6 version 0.1.0. Measured with Python 3.13.18
and Node 22.24.0 on Linux; CI repeats it with Python 3.12 and Node 26.

## Results

| Group | Command or file | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| Contracts CC-6 | `packages/py/qe_core/tests/test_plc_contracts.py` | 64 | 0 | 0 |
| Parser, types, limits | `test_language_and_scan.py`, `test_limits_and_literals.py` | 47 | 0 | 0 |
| Timers and counters | `test_function_blocks.py` | 10 | 0 | 0 |
| Scan and motor-starter plant | `test_scan_study.py` | 13 | 0 | 0 |
| Event preview through the API | `tests/integration/plc/test_event_preview.py` | 1 | 0 | 0 |
| Program faults through API and CLI | `tests/integration/plc/test_study_failures.py` | 4 | 0 | 0 |
| Suite routing, all suites | `tests/integration/test_phase2_routing.py` | 22 | 0 | 0 |
| Report, Markdown and PDF | `packages/py/qe_report/tests/plc` | 8 | 0 | 0 |
| Web workspace, unit | `apps/web/tests/plc` | 3 | 0 | 0 |
| Browser with the real API | `apps/web/e2e/plc` | 2 | 0 | 0 |
| Freeze and corner cases | `tests/benchmarks/automation` | 26 | 0 | 0 |

**Not run:** comparison with any other PLC product, hardware, worked examples of the private textbooks (none exist for the PLC
suite yet; Bolton's printed precedence example is part of the language tests), other browsers than Chromium.

## Does the freeze notice a change?

Four small changes were made to the engine, one at a time, and undone. Each one was noticed.

| Change | Tests that failed |
| --- | --- |
| Timers finish after the preset instead of at it | 13 |
| `<=` behaves as `>=` | 9 |
| CTU counts one past its preset | 11 |
| The default preset of a counter is 1 instead of 0 | 10 |

## Input hashes (SHA-256)

| File | Hash |
| --- | --- |
| `tests/fixtures/plc/motor_starter/model.json` | `1120056eb8009902a6b570f56bc678ededd77c833d3c60abd300c00b22cf8834` |
| `tests/fixtures/plc/motor_starter/scan.json` | `753356fbe332fdc09805118808fcf7cd31d35800e34d53d54d91a15b30d24843` |
| `tests/fixtures/plc/motor_starter/events.json` | `0d0fdb6ed211479fb6ba18da6ba32b63f6514fbc79b7a9799691aac2a722df39` |
| `examples/plc/motor_starter/starter.json` | `6d31a67fa6baafa9405e1fb64a536d4d2eb4ea57ec3f4e0fb56dccc1aafc94f8` |
| `examples/plc/motor_starter/scan.json` | `300a970115780c971fd706a71d9a192ccaf63c650bdba6453b9f33bdcb508443` |
| `examples/plc/motor_starter/starter-events.json` | `f098bed35688fdb0d38778c193d1141aa45a177fcac58d605654387d56eb8bad` |
| `tests/benchmarks/automation/frozen/quantic-st-0.1.json` | `9646541858f0592c60f4d171e098450bc8ea642480b29afb158d0f922bc7fdbd` |

## What the freeze taught

1. **An omitted input is reset, not kept.** `C(CU := Pulse)` without `PV` uses `PV = 0`, so the counter never counts and gives no
   warning. Documentation of a reference product states the opposite rule for IEC 61131-3: a missing input keeps the value of
   the previous call (register, AF7). `quantic-st-0.1` stays as it is; the new language profile follows the standard rule.
2. **A pulse shorter than a scan can vanish.** An input that is TRUE from 250 ms to 299 ms is never seen by a program that scans
   every 100 ms. That is how a cyclic controller works, and a point for the commissioning lessons.
3. **Time without calls counts.** A TON that is called at 0 ms and next at 300 ms is finished at 300 ms with a 200 ms preset.
   Other controller families may count only the time of the calls (register, AF6).
