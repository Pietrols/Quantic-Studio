# Motor starter

One motor starter written twice, in ladder (MotorLadder) and in Structured Text (MotorText), each with its own contactor and overload relay. Both hear the same buttons.

| File | Holds |
| --- | --- |
| `automation.json` | the programs, tags and two studies |
| `commissioning.expected.csv` | start, stop, trips, resets and refused starts, worked out by hand |
| `power-failures.expected.csv` | three power failures, warm and cold, worked out by hand |

```
qe automation run examples/automation/plc_motor --study commissioning --expect examples/automation/plc_motor/commissioning.expected.csv
qe automation run examples/automation/plc_motor --study power-failures --expect examples/automation/plc_motor/power-failures.expected.csv
```

Or copy the folder into your project root, open it, choose the tab PLC and run the studies there. "Commissioning trace (CSV)" gives the run as a table.

All numbers are invented for teaching. Nothing here is a safety function.

More: `docs/learning/commissioning-a-motor-starter.md`.
