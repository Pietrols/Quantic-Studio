# What a controller remembers when the power fails

The lights go out on the plant. After two seconds the power is back. What does the controller know now? This note is about that question, because
a wrong answer can cost a batch, or a finger.

## The concept

A controller has two kinds of memory:

- **Working memory.** Fast, and empty without power. Everything is here unless you say otherwise.
- **Retained memory.** It keeps its content without power. Only variables that you mark are here. In Structured Text the word is `RETAIN`.

And there are two ways to start:

| Start | Marked variables | All others |
| --- | --- | --- |
| **Warm** | go on with their last value | start value |
| **Cold** | start value | start value |

A power failure ends with a warm start. A cold start is something that a person chooses, for example at commissioning.

Think of a night watchman with a notebook. A warm start: he falls asleep, wakes up and reads his notebook. He knows the number of rounds, but he does
not remember where he was going. A cold start: a new watchman with an empty notebook.

```text
switch off:
    throw away every run that has not ended
    open the contactors
switch on:
    every variable = its start value
    if warm: marked variables = value after the last completed run
    release the cyclic tasks
```

## State, again

In `plc-controller-runtime.md` a run was $S_{k+1} = F(S_k, e_k)$. Now split the state into a kept part and the rest: $S = (r, w)$. The start values are $S_0 = (r_0, w_0)$.

$$\text{warm: } S = (r_k, w_0) \qquad \text{cold: } S = (r_0, w_0)$$

Look at the warm one. $(r_k, w_0)$ is a **mix**: one half from today, one half from the first day. Your program never had this state before. In a normal run,
from $S_0$ step by step, it cannot be reached. That is why programs that worked for years do strange things after a power failure.

So a rule for every kept variable: **does it make sense together with start values of all others?**

- A total of litres: yes. It does not depend on anything else.
- Step 7 of a sequence, while the valves of step 7 are closed again: no.
- "The pump is running", when all contactors are open: certainly not.

## By hand

`examples/automation/plc_restart`. The program runs every 100 ms. The pump gives 0.02 m³ in each run in which the contactor is closed. All numbers are invented.

- At 200 ms somebody presses start. The contactor closes. From 300 ms on the program sees it: 300, 400, ... 1000 are 8 runs, so $8 \cdot 0.02 = 0.16$ m³.
- At 1050 ms the power fails for 400 ms.
- At 1450 ms the controller is back. The output `Run` was not kept, so the pump is off. The total is still 0.16.
- At 2050 ms somebody presses start again. From 2150 to 2950 ms are 9 runs: $0.16 + 9 \cdot 0.02 = 0.34$ m³.

After a cold restart the total would be $9 \cdot 0.02 = 0.18$ m³.

In the result you read 0.3400000035762787. That is no mistake of the restart: a `REAL` has about 7 digits, and 0.02 is no exact number for a computer.

## What to keep

| Keep | Do not keep |
| --- | --- |
| totals, operating hours, number of starts | commands: run, open, start |
| settings that people entered | steps of a sequence, unless you wrote the way back into it |
| calibration values | states that you can measure: open, closed, level |
| the number of the present batch | alarms that are calculated anyway |

A measured value is always better than a remembered one. The valve can have been moved by hand while the controller was off.

## A machine must not start by itself

Mark `Run` as kept and look what happens at 1450 ms: the power is back, and the pump starts. Nobody pressed anything. If somebody took the failure as
a chance to clean the coupling, his hand is there now.

The classic circuit with a start button and a holding contact opens by itself when the voltage is gone. People in a plant expect that. Your program
should do the same, and it does it if the holding output is **not** kept. The simulation warns you with `MOTOR_RESTARTS` when a contactor closes again at once.

A warning in a simulation is no protection. That needs a circuit which prevents an unexpected start, whatever the program does.

## Three traps

**The half kept pair.** You keep the counter and not the edge detector in front of it. A part stands in the light barrier during the failure. After the
restart the detector has forgotten that it saw it, finds a "new" edge and counts the part twice. What belongs together is kept together, or not at all.

**The tag that is overwritten.** You mark the tag `TotalWater`, but not the variable `Total` in the program. After the restart the tag is right for one moment. Then the program
writes its own total, 0, into it. The simulation says `RETAIN_SHORT`.

**The kept fault.** A program divides by a value that became 0, and this value is kept. The controller stops. A warm start brings the 0 back and it stops
again, every time. Only a cold start helps, and it costs you all totals. So check a kept value before you use it, as you would check one that a person typed in.

## A changed program

You correct a program and load it. What about the kept values? This tool compares names and types: what fits is taken, everything else is named. Real
systems are often more strict and set **all** of them back when the list has changed. So before you load: write the totals down.

## Check yourself

A task runs every 100 ms. `N` is kept, `M` is not. Each run does `N := N + 1; M := M + 1;`. The runs take no time. The controller is switched off at 450 ms for 300 ms, warm.
What are N and M at 1000 ms?

Answer: runs at 0, 100, 200, 300 and 400: N = 5, M = 5. On again at 750 ms: runs at 750, 850 and 950. N = 8, M = 3.

And if each run takes 60 ms? The run that started at 400 ms would end at 460 ms, so it is cut and gives nothing: N = 4 when the power fails. After it
runs start at 750, 850 and 950 ms and end at 810, 910 and 1010 ms. At 1000 ms two have ended: N = 6, M = 2.

## Read further

- Rules and their sources: `docs/specs/controller-restart.md`
- What a cycle is: `docs/learning/plc-controller-runtime.md`
