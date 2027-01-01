# Commissioning: signal by signal, by hand, and with a clock

The program is written and works on your desk. Now it meets the plant. This note is about the three questions of that day:

1. Is every wire where the program thinks it is?
2. How do I test a part of the program when the rest of the plant is not ready?
3. Has the controller time for all of it?

## 1. The signal list

Before anybody starts a motor, one person stands at the field device and one at the screen. "S1, pressed." "I see it." Then the next one. It is boring, and it finds most of the mistakes of a new plant.

For that you need a list: each signal with its source and its destination. In the workbench it makes itself, from cards, programs, motor starters and devices. Three remarks deserve your attention:

- **Several sources.** Two things write one tag. The last one wins, and which one is last can depend on a millisecond. This is always worth a question.
- **No source.** Nobody gives this tag a value. In a study that is you. In a plant it is a forgotten channel.
- **Nothing uses it.** Perhaps a counter that somebody reads on a screen. Perhaps a wire for a function that nobody programmed.

## 2. Holding a signal by hand

The contactor is not installed yet, so its feedback stays FALSE, and your program stops the start with a fault after 200 ms. You want to test what comes after. So you hold the feedback at TRUE. Other tools call this *to force*.

What happens in a scan:

```text
read the inputs
    write the held values            <- the program sees them
run the programs
    write the held values again      <- the outputs see them
give the outputs
```

Two consequences, and both surprise people:

- A held **output** does not change what the program thinks. It writes FALSE, and outside is TRUE. Program and plant now have different opinions.
- A held **input** is a lie to the program. Every interlock that looks at it is blind.

Try it with the example `plc_ladder`. In "One starter in two languages" the second start fails, because the contactor does not answer. Start a session, press "Allow overrides", hold `Contactor` at TRUE, and continue. No fault. Did you repair
anything? No. You have switched off the supervision. On a real motor you would not know any more whether the contactor has closed.

### What a test with an override proves

Say it as a sentence: "**If** the feedback is TRUE, the program goes on with step 2." That is a true and useful result. It is **not**: "the start works". Therefore the result says on its first lines which signals were held, and the report does too.

### Write it down

Overrides are forgotten. The test was at 16:30, the shift ended at 17:00, and the interlock is blind for a year. So in most plants there is a list: which signal, at which value, since when, by whom, why, and who takes it back. Here the session writes the first
half of it for you ("Overrides so far"), and "Keep as a study" turns it into something that anybody can run again. That makes a difference: "I tried it and it worked" becomes "run this study".

Look also at **Something else wanted**. It says how often the plant or the program gave another value while you held the signal. Zero means that the override changed nothing. You do not need it. A large number means that somebody else has another opinion, and it is worth to know why.

## 3. The task monitor

A controller has one CPU for all its tasks. Three tasks of 2 ms each in a period of 5 ms need 6 ms. Where do they get it?

Add up the shares. For a task with run time $C$ and period $T$ the share is $C/T$:

$$U = \sum_i \frac{C_i}{T_i}$$

| Task | C | T | share |
| --- | --- | --- | --- |
| Fast | 1 ms | 10 ms | 0.10 |
| Main | 8 ms | 40 ms | 0.20 |
| Slow | 60 ms | 200 ms | 0.30 |
| | | | **0.60** |

Above 1 it cannot work at all. Below 1 it can still go wrong: a share says nothing about **when**. A slow task with the highest priority holds the CPU for 60 ms, and the fast one misses six of its releases, at a load of 60 %.

That is why there is a second view: choose a moment, and see what each task does. *Runs*, *interrupted*, *waits*, *idle*. Go to the moment of a missed deadline and ask one question: **who had the CPU?** That one is the reason, not the task that was late.

## Try it

1. Make a field device for each button of `plc_restart`, and read its signal list aloud, as on commissioning day.
2. In a copy of the first study of `plc_restart`, press the stop button at 500 ms and hold the output `PumpCoil` at TRUE from 400 ms to 900 ms. What does the program think? What does the motor do?
3. In `plc_limits`, choose the moment of the first lost piece in the task monitor. Who had the CPU?
4. A colleague shows you a green test report with two overrides. Which two questions do you ask?

## Limits of this model

An override here acts on a simulation. On a real machine a held output moves metal. There it needs a safe plant, a permission, and a second person who watches, and the rules of your site and of the maker come before this note. The times of the tasks are your assumptions, and no real controller was measured.

Rules: `docs/specs/controller-overrides.md`. Before this note: `plc-debugging.md`, `plc-tasks-and-priorities.md`, `plc-deadlines-and-watchdog.md`.
