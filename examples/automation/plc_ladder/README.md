# Ladder and Structured Text

One controller, one task, four program units. Copy the folder into your project root, open it and choose the tab PLC.

| Unit | Language | Shows |
| --- | --- | --- |
| StarterLadder | ladder | a latch with stop and overload, a timer that watches the contactor, a set and a reset coil |
| StarterText | Structured Text | the same program in statements, with the same inputs |
| Flasher | ladder, function block | two timers that start each other |
| Sump | ladder | comparisons, a pump between two levels, an edge that counts starts, and the Flasher in a rung |

Walk through it:

1. Run "One starter in two languages". The first start is normal. At the second one the contactor does not answer, and after 200 ms both programs raise the fault in the same scan.
   `Coil_Ladder` and `Coil_Text` change at the same times.
2. Run "The sump fills and empties". The lamp starts to flash when the level has been high for two seconds.
3. Open Sump, choose the study "The sump fills and empties" under Debug and press Start. Set a breakpoint on rung 4, continue, and step: filled parts carry power.
   "Step into" at the Flasher goes inside the block.

All programs and all numbers are invented for teaching. Nothing here is a safety function.

More: `docs/learning/ladder-diagrams.md`, `docs/specs/plc-ladder.md`.
