# PLC restart

A pump with a start button, a stop button and an overload relay. The program counts its water and its starts. At 1050 ms the power fails for 400 ms.
The project shows what a controller remembers. Copy the folder into your project root, open it and choose the tab PLC.

| Value | Marked "Keeps its value" | After a warm restart | After a cold restart |
| --- | --- | --- | --- |
| Total water, number of starts | yes | goes on | 0 |
| Water since the start, the output that holds the pump | no | 0, and the pump stays off | 0, and the pump stays off |

Walk through it:

1. Run "Power fails, warm restart". The total goes on, the pump waits until somebody presses the start button again at 2050 ms.
2. Run "Cold restart". Everything starts at 0.
3. Open the program, choose "More" at the output Run and mark "Keeps its value". Run the first study again: now the pump starts by itself as soon as the
   power is back. The result warns you. Take the mark away again.
4. Press "New study that begins with these values". The new study goes on where the first one ended.

A total that is kept needs the mark at two places: at the variable of the program and at the tag. If only the tag has it, the program overwrites it in its
first run. The study says so.

All programs and all numbers are invented for teaching. Nothing here is a safety function.

More: `docs/learning/plc-restart-and-retain.md`.
