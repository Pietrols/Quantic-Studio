# Timers, counters, edges and latches

## An edge is a memory of one bit

A PLC sees a push button as TRUE for many scans. To count presses you need the moment of change. That takes one bit of memory:

$$Q_k = CLK_k \wedge \neg CLK_{k-1}$$

```
R_TRIG:  Q := CLK AND NOT before;   before := CLK;
```

| Call | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| CLK | 0 | 1 | 1 | 0 | 1 |
| Q | 0 | 1 | 0 | 0 | 1 |

"Before" means the previous **call**, not the previous scan. If you put the call inside an IF, the block sleeps, and an edge that
happens meanwhile shows up later, or never.

## Latches: who wins?

SR and RS hold a bit. They differ only when both inputs are TRUE. For a motor, stop must win, so use RS:

```
Motor(SET := Start, RESET1 := Stop OR Trip);
```

Remember it this way: the input with the 1 in its name wins.

## Timers measure from a start time

$$ET = \min(t - t_{start},\ PT) \qquad Q_{TON} = (ET \ge PT)$$

The block does not count scans. It writes down when IN became TRUE and subtracts. With a scan period $T$ the output comes at the first
scan at or after PT, so it can be late by up to one scan:

$$PT \le t_Q < PT + T$$

A 15 ms timer in a 10 ms task switches after 20 ms.

## Three traps

**1. The skipped call.**

```
IF Running THEN Delay(IN := TRUE, PT := T#5s); END_IF;
```

When Running falls, the timer is not reset. It is not called at all, so Q keeps its value. When Running comes back a minute later, more
than 5 s have passed since the start and Q is TRUE at once. Write it like this:

```
Delay(IN := Running, PT := T#5s);
```

**2. The omitted input.** `Delay(IN := Running);` uses the PT of the last call. That is handy when you set PT once. If no call ever gives
PT, it stays 0 and the timer switches at once. Our build warns you about that.

**3. The count beyond the preset.** Our CTU stops at PV, as in Bolton. Some products count on. Q is the same in both, CV is not. For a
production total use your own DINT and an R_TRIG.

## Same name, different behaviour

TON and CTU exist in every PLC, but the corners differ: the first call, a preset that changes, both edges at once. So a simulation that agrees
with our rules is evidence for your logic, not proof for your PLC. The specification lists each corner and says whether it has a source or is our
choice. Before you trust a corner on the plant, test it on the real controller.

## Try it

Predict Q and ET for each scan, then run it.

```python
from qe_plc.ir import run_ir
from qe_plc.st import build

text = """
PROGRAM P
VAR_OUTPUT N : INT := -1; END_VAR
VAR Good, Trap : TON; Running : BOOL; END_VAR
N := N + 1;
Running := N < 2 OR N > 7;
Good(IN := Running, PT := T#500ms);
IF Running THEN Trap(IN := TRUE, PT := T#500ms); END_IF;
END_PROGRAM"""
for scan in run_ir(build(text), period_ms=100, duration_ms=1000)["scans"]:
    print(scan["time_ms"], scan["blocks"])
```
