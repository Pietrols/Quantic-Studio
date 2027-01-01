# PLC limits

A metal detector on a belt gives a pulse of 2 ms for each piece of metal. Four pieces come quickly after each other. The project shows deadlines,
a watchdog and an event queue. Copy the folder into your project root, open it and choose the tab PLC.

| Task | Starts | Priority | Program | Assumed time of a run |
| --- | --- | --- | --- | --- |
| Metal | when the detector sees metal | 1 | counts the pieces | 15 ms |
| Main | every 50 ms, watchdog 60 ms | 5 | opens the reject gate for a second | 20 ms |

Walk through it:

1. Run "Four pieces, no queue". Two of four pieces are counted. The others came while the counting task still ran.
2. Run "Four pieces, queue of three". Nothing is lost in the queue, but the counting now holds the CPU for 60 ms. The watchdog of Main stops the
   controller at 260 ms.
3. Give the watchdog of Main 100 ms and run again. All four pieces are counted. Main misses its deadline once.
4. The real cure: the counting needs 15 ms, which is far too much for one addition. Set its time to 1 ms and remove the queue.

All programs and all numbers are invented for teaching, also every execution time. They are not those of a certain detector or controller.
Nothing here is a safety function.

More: `docs/learning/plc-deadlines-and-watchdog.md`.
