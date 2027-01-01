# Tasks, priorities and why a pulse can get lost

In `plc-controller-runtime.md` one task ran everything. That is simple, but it makes all programs as slow as the slowest one. A belt scale gives a
pulse of 20 ms, and a calculation needs 40 ms. If both share one cycle, the pulse comes and goes while the CPU calculates.

This note shows how several tasks solve that, and what new problem they bring.

## The concept

A CPU does one thing at a time. A **task** says when a group of programs must run, and its **priority** says who may go first:

- A **cyclic** task is released every period $T$.
- An **event** task is released when a tag goes from FALSE to TRUE.
- When several tasks are released, the most urgent one runs. Here 0 is the most urgent.
- When a more urgent task is released in the middle of a run, it **interrupts**. The other one goes on later, where it stood.

Think of a workshop with one mechanic. The routine service takes all morning. When a conveyor stops, he puts the tools down, repairs it, and
goes on with the service. The service ends later, and nobody minds. The other way round would cost production.

```text
repeat:
    if the running task has no time left:  it ends and gives its outputs
    put the events and releases of this moment into the waiting list
    take the most urgent of the waiting tasks and the running one
    if it starts now:  copy its inputs, calculate, note the time it will need
    go to the next moment at which something happens
```

This way of simulating is called **event driven**. Nothing can change between two such moments, so the program jumps from one to the next.

## The numbers

Each run needs an execution time $C$. Two numbers describe how well a schedule works.

**Load** of the CPU, for cyclic tasks:

$$U = \sum_i \frac{C_i}{T_i}$$

Above 1 there is more work than time, and some releases never get a run.

**Response time** $R$: from the release of a task to its end. It is longer than $C$, because more urgent tasks take their share. In the time $R_i$ a
more urgent task $j$ is released $\lceil R_i / T_j \rceil$ times, and each time it needs $C_j$:

$$R_i = C_i + \sum_{j\ \text{more urgent}} \left\lceil \frac{R_i}{T_j} \right\rceil C_j$$

$R_i$ stands on both sides. You solve it by repeating: start with $R = C_i$, put it in on the right, and go on until it stops changing.

### By hand

The project `examples/automation/plc_tasks`, without the event task. All numbers are invented.

| Task | $T$ (ms) | $C$ (ms) | Priority |
| --- | --- | --- | --- |
| Fast, counts pulses | 10 | 1 | 2 |
| Main, belt motor | 50 | 2 | 5 |
| Slow, mass flow | 100 | 40 + 24 statements x 0.02 = 40.48 | 10 |

Load: $1/10 + 2/50 + 40.48/100 = 0.545$.

Response time of Slow:

$$R = 40.48 \rightarrow 40.48 + \lceil 4.048 \rceil \cdot 1 + \lceil 0.81 \rceil \cdot 2 = 47.48 \rightarrow 40.48 + 5 \cdot 1 + 1 \cdot 2 = 47.48$$

It stopped changing: 47.48 ms. Run the study and look at the schedule. The run that was released at 700 ms needed 47.68 ms, because
somebody pulled the cord and the event task took its 0.2 ms too.

## Now make the wrong task urgent

Give Slow the priority 1. No program changed. Load is nearly the same. But now 40 ms pass in which the counting task cannot run. It should run every
10 ms, so **four releases in a row are lost**, and a pulse of 20 ms can come and go in that time. The study counts 9 pulses instead of 16.

The mass flow is far too low, and nothing reports a fault. On a real plant you would check the scale, the cable and the
card before you think of a priority.

A rule that helps: **the shorter the period, the more urgent.** For cyclic tasks whose run must end before their next release this is the best fixed
order there is. It is known as rate-monotonic order.

Another rule: a pulse must last longer than the longest gap between two runs of the task that reads it.

## Shared values need care

Slow reads `PulseCount` at its start. In the middle of its run, Fast interrupts and counts one more. Which number does Slow use now?

- **Here:** the old one, to its end. Each task works on a copy that it took at its start.
- **On a controller without a copy:** the old one before the interruption and the new one after it, **in one and the same run**.

Think of `Difference := Count - Last; Last := Count;`. If `Count` changes between the two statements, one pulse is missing in `Difference` and
already included in `Last`. It is lost forever. This happens only when the interruption falls exactly there, perhaps once a week. Such a
mistake cannot be found by watching the program.

The study cannot tell you which kind of controller you have. It tells you with `CHANGED_WHILE_INTERRUPTED` where the question matters. The cure
is easy: at the start of the slow program copy the shared value into a variable of your own, and work only with that.

Two more rules:

- **One writer for each tag.** When two tasks write one tag, the last one wins, and who is last can change from run to run.
- Values that belong together, such as a number and its valid bit, must be written by one task.

## Event tasks

An event task answers at once and costs nothing while nothing happens. But it has its price: a contact that bounces releases it ten
times, and with a high priority it can keep everybody else from running. Most signals are better read by a fast cyclic task.

A pull cord or an emergency stop does **not** belong into an event task of a normal controller, however urgent. It belongs into a safety circuit.

## Check yourself

Tasks A ($T = 20$, $C = 5$, most urgent) and B ($T = 50$, $C = 20$). All start at 0. When does the first run of B end, and what is the load?

Answer: $R = 20 \rightarrow 20 + 1 \cdot 5 = 25 \rightarrow 20 + \lceil 25/20 \rceil \cdot 5 = 30 \rightarrow 20 + 2 \cdot 5 = 30$. So B ends at 30 ms: it runs from 5 to 20
and from 25 to 30. The load is $5/20 + 20/50 = 0.65$.

## Read further

- Rules and their sources: `docs/specs/controller-tasks.md`
- M. Joseph and P. Pandya, "Finding Response Times in a Real-Time System", The Computer Journal 29(5), 1986, pp. 390-395
- C. L. Liu and J. W. Layland, "Scheduling Algorithms for Multiprogramming in a Hard-Real-Time Environment", Journal of the ACM 20(1), 1973, pp. 46-61, on the rate-monotonic order
