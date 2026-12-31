# How several programs share one controller

You know the scan of one program: read inputs, run the statements, write outputs. A real controller runs many programs. This note shows
what then decides **when** a value arrives.

## The concept

A **task** is a clock with a list. Every period $T$ it starts and calls the programs of its list, from top to bottom. The programs do
not talk to each other. They leave values in **tags**, and the next one picks them up. Think of a workshop with one bench and one worker
at a time: whoever comes later finds what the earlier ones put on the bench.

Each cycle has four parts:

```text
for k = 0, 1, 2, ...          # time t = k * T
    sample:   put the values from outside into the tags
    for each program in the list:
        inputs  = copy of its tags
        run the program once
        tags    = its outputs
    commit:   the outside sees the tags from t + T on
    process:  the motor starter moves with the new coil
```

## The process image

Inputs are read once, before the first program. If a pushbutton changes in the middle of a cycle, all programs still see the old value.
That is on purpose: two programs that disagree about the same button in the same cycle would be very hard to debug.

An event at time $t_e$ is therefore seen first in cycle

$$k = \left\lceil \frac{t_e}{T} \right\rceil$$

With $T = 100$ ms, a button pressed at 210 ms is seen in cycle 3, at 300 ms. If it is released at 260 ms, **no** program ever sees it. A
pulse is certain to be seen only when it is at least one period long:

$$t_{pulse} \ge T$$

The study warns you with `EVENT_TOO_SHORT`.

## Why a value can arrive one cycle late

Program A writes tag $x$, program B reads it. Let $x_k$ be what A calculates in cycle $k$.

| Order in the list | B sees in cycle $k$ | Delay |
| --- | --- | --- |
| A, then B | $x_k$ | none |
| B, then A | $x_{k-1}$ | one period |

In a chain of $n$ programs in the wrong order, each step adds a period: $t_{delay} = (n-1)\,T$. With 5 programs and $T = 100$ ms that is
400 ms. Nobody wrote a timer, and still the plant reacts later.

Try it in the example project `plc_basics`, study "Tank and horn together" (all its numbers are invented):

1. `TankPump_1` raises `LevelLow` in the cycle at 2100 ms. `AlarmHorn_1` comes after it and starts the horn in the same cycle.
   The outside sees both from 2200 ms.
2. Open tab 1 and press "Earlier" on `AlarmHorn_1`. Run again. The horn now starts at 2300 ms, one period later, with the same programs.

There is a second delay that no order removes. The coil leaves at the end of a cycle, the contactor moves, and its feedback is read at the start of the
next cycle. Such a loop through the plant always costs at least one period.

## Two writers

When A and B both write tag $x$, the last one in the list wins, in every cycle. The other one looks correct on its own and has no
effect. This is a classic fault on site: "the output does not come on, but my rung is true". Rule for your own programs: **one tag, one writer**. The study
warns with `SEVERAL_WRITERS`.

## When a program fails

Suppose program 2 of 3 divides by zero. Program 1 has already written its tags in this cycle. If those counted outside, the plant would
get half a cycle: a mix of new and old decisions. The runtime puts all tags back to the last commit, stops, and shows you the program and the line.
This is a choice of this tool. On a real controller, read in its manual what the outputs do when the CPU stops.

## State, and why a run can be continued

Everything a controller remembers between two cycles is its state $S_k$: tags, variables inside programs, timers, counters, edges and
the contactor. A cycle is a function of it and of the events:

$$S_{k+1} = F(S_k, e_k)$$

There is nothing else, no clock of the computer and no chance. So the same start and the same events always give the same run, and a run that is
saved at cycle $k$ goes on exactly as if it had never stopped. This is what makes a test of a control program worth something.

## Check yourself

$T = 50$ ms. Order: C, B, A. A reads a sensor and writes $x$; B reads $x$ and writes $y$; C reads $y$ and writes the valve. The sensor changes at 120 ms.
When does the valve get the new value?

Answer: A sees it in cycle $\lceil 120/50 \rceil = 3$, at 150 ms. B sees $x$ in cycle 4, C sees $y$ in cycle 5, at 250 ms. The valve gets it at
the end of cycle 5, at 300 ms. In the order A, B, C everything happens in cycle 3 and the valve gets it at 200 ms.

## Read further

- Rules and their sources: `docs/specs/controller-runtime.md`
- Bolton, Programmable Logic Controllers, 6th ed., section 4.3, pp. 106-107, on the scan
