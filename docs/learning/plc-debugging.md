# How to find a fault in a program by walking through it

A study tells you **what** happened. A debugger shows you **why**: which statement gave which value, in which order. This note explains the tools and what they do
to time, and what the same tools do on a real plant.

## Time stands still between two statements

In a scan the program runs its statements one after the other, but for the outside a scan is one moment: inputs are read at $t_k = k\,T$ and outputs count
from $t_k + T$. When you stop before a statement you are **inside** this moment. The clock of the simulation shows $t_k$ for as long as you look, so a timer does not run
on while you think.

How does the debugger do that? It does not pause a running program. It knows the state $S_k$ at the start of the scan and the number $n$ of statements that have begun. For each step it
runs the scan from $S_k$ again and stops at $n + 1$:

```text
position = (state before scan k, n)
step into:
    load the state before scan k
    run statements, count them
    stop before statement n + 1 and show all values
```

This works because the run is deterministic: the same state and the same inputs give the same scan. It is also why "Back" can be exact.

## The four steps

Take this text, with the caret before line 1:

```text
1  Level := Scale(Raw := LevelRaw);   // calls a function
2  Low := Level < 20.0;
```

| Step | Stops at |
| --- | --- |
| Step into | the first statement **inside** `Scale` |
| Step over | line 2; the function runs as a whole |
| Step out | from inside `Scale`: line 2 |
| Next scan | after the last program, when the outside sees the new values |

Start coarse and go finer: "Continue" to a breakpoint, "Next scan" until the value is wrong, then step over, and step into only the call that gives the wrong value.

## Breakpoints

A breakpoint is a question: "stop when you come here". Put it on the statement that sets the output that is wrong, inside its `IF`. Then the program stops only when the condition is true, and
you see at once which scan it was. A breakpoint in a loop stops in every turn.

## Try it

Open `examples/automation/plc_basics`, tab 2, program `AlarmHorn` (all its numbers are invented).

1. Click on line 3, choose the study "Tank and horn together" and press Start.
2. Watch `LevelLow` and `TankPump_1.Delay.ET`, then press "Continue" until the value beside line 3 is TRUE.
3. Which program wrote `LevelLow`, and in which scan? Look at the open calls and at the tags outside.

`Delay` is a TON with `PT` = 500 ms. The level falls below its limit in the scan at 1600 ms, so at $T = 100$ ms the alarm must come in the scan where

$$ET = t_k - 1600 \ge 500 \;\Rightarrow\; t_k = 2100\ \text{ms}$$

The outside sees it from 2200 ms. Compare that with the timeline.

## Forcing, and why it can hurt people

"Hold" keeps a tag at a value, whatever the plant or the program says. Other tools call it **force**. One scan with a forced value $f$:

```text
read inputs -> write f -> run the programs -> write f again -> outputs
```

The second write is important. A program may give the tag another value inside the scan, and later programs see that value. The outside always sees $f$.

In this simulator an override is a harmless question: "what would the program do if this switch were closed?" On a real controller it moves real machines:

- A forced permissive or overload contact **removes a protection**. The motor starts although the guard is open.
- A force stays when you walk away. Some systems even keep it after a restart (ABB Automation Builder does so by default). The next shift does not know about it.
- A forced output does not listen to the emergency logic in the program.

So on site: ask for the permit, tell the operator, write each force in the log, remove every one, and check the list of forces before you leave. A breakpoint on a real controller is no
better: it stops the program, and nobody controls the plant while you read.

## Check yourself

1. $T = 50$ ms and you stop in scan 12. What time does the clock show, and what does it show after five minutes of looking?
   Answer: $12 \cdot 50 = 600$ ms, both times.
2. Program A writes `Run`, program B reads it. You hold `Run` at FALSE, and A calculates TRUE. What does B see when it comes after A?
   Answer: TRUE, inside the scan. The outside sees FALSE. When B comes before A, it sees FALSE.
3. "Step over" on a call with a breakpoint inside it: where does it stop?
   Answer: at the breakpoint.

## Read further

- Rules and their sources: `docs/specs/plc-debugger.md`, `docs/sources/entries/plc-debugging-pages-2026-12-31.yaml`
- The order inside a scan: `docs/learning/plc-controller-runtime.md`
