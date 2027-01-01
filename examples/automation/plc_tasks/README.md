# PLC tasks

One controller with four tasks. It shows what a priority does. Copy the folder into your project root, open it and choose the tab PLC.

| Task | Starts | Priority | Program | Assumed time of a run |
| --- | --- | --- | --- | --- |
| Cord | when somebody pulls the cord | 1 | remembers that the cord was pulled | 0.2 ms |
| Fast | every 10 ms | 2 | counts the pulses of a belt scale | 1 ms |
| Main | every 50 ms | 5 | belt motor | 2 ms |
| Slow | every 100 ms | 10 | mass flow from the counted pulses | 40 ms and 0.02 ms for each statement |

A smaller number is more urgent. Two studies run the same second: one with the assumed execution times, one without.

Try this: run the first study and read the signal PulseCount. All 16 pulses are counted. Then give the task Slow the priority 1 and run the
study again. Only 9 pulses are counted, because the slow task holds the CPU for 40 ms and a pulse lasts 20 ms. No program has a mistake.
The result names the pulses that nobody saw and the releases that had no run.

All programs and all numbers are invented for teaching: 0.5 kg for each pulse, the pulses themselves and every execution time. They
are not those of a certain scale, belt or controller. The pull cord shows an event task. It is not a safety function: a real one stops the belt
through its own safety circuit.

Without the browser: `uv run qe automation run examples/automation/plc_tasks --study with-times --out out`

More: `docs/learning/plc-tasks-and-priorities.md`.
