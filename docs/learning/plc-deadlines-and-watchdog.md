# Deadlines, budgets and the watchdog

`plc-tasks-and-priorities.md` showed when tasks run. This note asks the next question: **is that good enough?** For this you need a limit to compare with.

## Four different questions

| Limit | Question | Clock starts | Interruptions count |
| --- | --- | --- | --- |
| Deadline $D$ | Does the answer come in time? | at the release | yes |
| Budget $B$ | Does the program itself need too much? | at the start | no |
| Watchdog $W$ | Does the program hang? | at the start | yes |
| Queue | How many events can wait? | - | - |

People mix them up, because all of them are "time". Think of a workshop again. A customer needs the pump on Friday: a **deadline**. The job was
quoted for three hours of work: a **budget**. If the mechanic has not come out of the pump room after a day, you go and look: a
**watchdog**. And there is a shelf for four waiting pumps: a **queue**.

A run can keep its budget and miss its deadline, because others were more urgent. Then changing the program does not help. Changing priorities does.
A run can exceed its budget and still meet its deadline, because nobody else needed the CPU. Today.

## The equations

Release $r$, start $s$, end $e$, time on the CPU $C$:

$$R = e - r \qquad \text{margin} = D - R \qquad \text{late if } R > D$$

$$\text{over budget if } C > B \qquad \text{watchdog acts at } s + W \text{ if } e > s + W$$

Always $C \le e - s \le R$. So for one run it makes sense to choose

$$B < W \quad \text{and} \quad W > \text{the longest } e - s \text{ that is still normal}$$

For a cyclic task the natural deadline is its period: $D = T$. A run that is late takes the place of the next one, and that release is lost.

## By hand

The project `examples/automation/plc_limits`. Main runs every 50 ms for 20 ms with a watchdog of 60 ms. Metal is an event task, more urgent, and needs 15 ms for
each piece. Pieces come at 210, 218, 226 and 234 ms. All numbers are invented.

**Without a queue:**

```text
200 - 210   Main
210 - 225   Metal, piece 1        218: piece 2 comes, Metal still runs, lost
225 - 226   Main
226 - 241   Metal, piece 3        234: piece 4 comes, lost
241 - 250   Main, ends            it needed 10 + 1 + 9 = 20 ms
```

Two of four pieces are counted. Main has $R = 250 - 200 = 50$ ms. Its deadline is 50 ms, so the margin is **0**. In time, but only just.

**With a queue of three:** nothing is lost, so Metal works from 210 to $210 + 4 \cdot 15 = 270$ ms without a break. Main waits in the middle of its run. Its
watchdog expires at $200 + 60 = 260$ ms and stops the whole controller.

The queue did not make the CPU faster. It only moved the problem from Metal to Main.

**With a watchdog of 100 ms:** Main ends at $270 + 10 = 280$ ms. $R = 80$ ms, margin $50 - 80 = -30$ ms. All pieces are counted, and Main was
late once.

## What a queue can repair, and what it cannot

A queue helps with a **burst**: many events now, few later. It needs room for the burst, and time afterwards to work it off.

It cannot help when events come faster than they are handled **all the time**. If every event needs $C$ and they come every $T_e$, then with $C > T_e$ the
queue grows by one every $T_e \cdot C / (C - T_e)$ ms on average, until it is full. After that you lose events as before, and every answer is late
as well. An event that waited 200 ms can be worse than a lost one: the piece of metal is past the gate.

So first make the run short. In this example 15 ms for one addition is the real mistake. With 1 ms all four pieces are counted, without any queue.

## The watchdog is no safety function

The watchdog finds a program that hangs. It is easy to believe that it makes the plant safe. It does not:

- It acts **after** the time $W$. Until then the outputs keep their last values, for example a running motor.
- It runs in the same CPU that has the problem.
- It sees only time. A program that is quick and wrong is fine for it.
- What the outputs do when the CPU stops is set on the output cards. If nobody set it, you do not know it.

A person is protected by a safety circuit that was designed and tested for it.

And one habit to avoid: a watchdog trips, somebody doubles the time, the message is gone. The message was the only one who told you that something
takes too long. First find out what it was. Then decide.

## Check yourself

A task with $T = D = 20$ ms needs $C = 6$ ms. A more urgent task runs every 10 ms for 3 ms. Watchdog $W = 8$ ms. Both start at 0. Does the task meet its deadline? Does the
watchdog act?

Answer: the urgent task has the CPU from 0 to 3. The task starts at 3 and would need until 9. That is before 10, so nobody interrupts. $R = 9$ ms,
margin 11 ms. The watchdog counts from the start: $9 - 3 = 6 < 8$, so it does not act. If $C$ grows to 8 ms, the task is interrupted at 10 and
ends at 14: $R = 14$, still in time, but $14 - 3 = 11 > 8$. The watchdog stops the controller at 11 ms, although no deadline was missed.

## Read further

- Rules and their sources: `docs/specs/controller-limits.md`
- Schedules: `docs/specs/controller-tasks.md`
