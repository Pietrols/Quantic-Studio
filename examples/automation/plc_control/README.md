# Level control: one loop, a cascade and a ratio

One controller, one task of 200 ms, two programs that control two equal tanks. Copy the folder into your project root, open it and choose the tab PLC.

| Unit | What it is |
| --- | --- |
| OneLoop | the level moves the valve |
| Cascade | the level asks for a flow, a second PID moves the valve, and an additive follows the flow |
| TankSim | a simulated tank. It stands in for the plant; a real project has no such block |
| PID, RATIO | the library quantic-control 1.0.0. Read them |

Walk through it:

1. "A small and a large step of the setpoint". In the large step the valve is open to its end for more than a minute. Look when it closes again: before the level has reached 2 m.
2. "The supply pressure drops". Compare `Level_One` with `Level_Cascade`: 25 mm and 2 mm.
3. "By hand, and without a measurement". At 120 s a person puts the valve to 60 %, at 140 s automatic goes on from there. From 200 to 230 s the level is not known, and the valve waits.

All numbers are invented for teaching and fit this tank only. No setting here is a proposal for a plant, and nothing here is a safety function.

More: `docs/learning/pid-in-a-controller.md`, `docs/specs/control-library-1.0.md`.
