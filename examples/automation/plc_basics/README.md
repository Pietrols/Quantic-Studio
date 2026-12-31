# PLC basics

A project for the PLC workspace. Copy the folder into your project root, open it and choose the tab PLC.

| Controller | What it shows |
| --- | --- |
| Authored motor starter | the example of the first PLC workspace (`examples/plc/motor_starter`), brought over with its events: start, feedback, overload trip |
| Tank PLC | Structured Text 1.0: a function, a function block, a list of modes, a group of limits, a delayed alarm and a counter. A second program in the same task sounds a horn from the shared alarm tag |

The network is empty; a project can hold a network, solar plants and PLC programs together.

All programs and all numbers are invented for teaching. The full scale of 20000 counts and the levels of the tank are example values
and not those of a certain card or plant. Nothing here is a safety function.

Walk through it in the browser: tab 2, program AlarmHorn, a click on line 3, then Debug and Start (`docs/learning/plc-debugging.md`).

Run it without the browser: `uv run qe automation run examples/automation/plc_basics --study tank-level --out out`, or all programs of the task together with `--study tank-horn`
