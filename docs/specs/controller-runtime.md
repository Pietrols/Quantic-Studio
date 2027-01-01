# Controller runtime for one task (WP-5.08)

The runtime runs all programs of one cyclic task in simulated time. Programs share tags, so one program can use what another one
calculated. Code: `qe_plc/runtime.py` (the cycle, checkpoints) and `qe_plc/controller.py` (the study of the kind `controller`).

It is a study tool. It is no real-time controller and no safety controller, and no conformance with IEC 61131-3 is claimed.

## One cycle

Cycle $k$ starts at $t_k = k\,T$, with $T$ the period of the task.

| Part | What happens | Source |
| --- | --- | --- |
| 1 Sample | Values from outside go into the tags: events of the study, then the feedback of the motor starters | inputs before the programs: T2, B1 |
| 2 Execute | Each program in the order of the list: read its tags, run once, write its tags at once | order of the list: T1, T2. Writing at once, not after the last program: (choice) |
| 3 Commit | After the last program the outside sees the tags, from $t_{k+1} = t_k + T$ | outputs after the programs: T2, B1. The full period as the delay: (choice), the same as for one program |
| 4 Process | The motor starters move with the committed coils; the programs see it in cycle $k+1$ | (choice), the same as for one program |

Sources: T1 and T2 are the CODESYS page and the ABB and WAGO pages in `docs/sources/entries/plc-task-pages-2026-12-31.yaml`. B1 is
Bolton, Programmable Logic Controllers, 6th ed., section 4.3, pp. 106-107. "(choice)" marks a rule of our own.

What follows from part 2:

- A program sees what an **earlier** program of the list wrote in the **same** cycle.
- It sees what a **later** program wrote in the **next** cycle.
- When several programs write one tag, the last one wins outside. The warning `SEVERAL_WRITERS` names them.
- The inputs of a program do not change while it runs, because it works on its own copy.

The order of the list `program_instances` in the model is the order of the calls. No contract change was needed.

## Events

An event counts from the first cycle that starts at its time or later: $k = \lceil t_e / T \rceil$. Events of one time keep the order of
the study. An event sets the tag once. A program that writes the tag can overwrite it.

| Situation | Answer |
| --- | --- |
| no program of the task reads the tag | error `EVENT_TARGET` |
| a program writes the tag before the first reader runs | error `EVENT_TARGET`, because the event could never be seen |
| a motor starter gives the tag its value | error `EVENT_TARGET` |
| the event comes after the start of the last cycle | warning `EVENT_TOO_LATE` |
| the value is replaced before the next cycle starts, such as a button pressed for less than a period | warning `EVENT_TOO_SHORT` |

## Faults (choice)

A division by zero, an index outside an array, a number outside its type or too many statements stops the controller in that cycle.

- The tags go back to the last commit. Nothing of the broken cycle reaches the outside, also not from programs that had finished.
- The motor starters do not move.
- The result has `status: stopped` and `valid_result: false`. It names the program, its line, the programs that had finished, the inputs
  of the program and its last statements.

Real products can behave differently: some set outputs to a safe value. That belongs to the configuration of the hardware and is not modelled.

## Checkpoint

`Controller.checkpoint()` gives the complete state between two cycles as JSON: the number of cycles, the tags, the memory of every
program with its timers, counters, edges and nested blocks, and the motor starters with what is held on them.
`Controller.resume(run, state)` goes on from it. With $S_k$ the state after $k$ cycles and $F$ the cycle, a run is
$S_{k+1} = F(S_k, e_k)$, so a run that is stopped at any $k$ and resumed gives the same values as a run without a stop. A test does this at every cycle.

A checkpoint carries the version of its form and an identity: the SHA-256 of period, programs, order, links, tags and processes. A
checkpoint of another controller, of another version, or with a value outside its type is refused with the place. Events and the length
of a run are not part of the identity, so one state can be the start of several studies.

A checkpoint is not a restart. [Warm and cold restart and kept values](controller-restart.md) belong to a study of the whole CPU. The [debugger](plc-debugger.md) uses checkpoints for every step.

`Controller.cycle` also takes tags that are held at a value (`forced`). Only the debugger uses it; a study never does.

## Limits (choice)

| Limit | Value | Answer |
| --- | --- | --- |
| cycles times programs in one run | 100,000 | `RUN_LIMIT` |
| statements of one program in one cycle | the step limit of its program, 1,000,000 | fault with the line |
| stored detail | about 16 MB of scans, about 8 MB of changes | the rest is counted and not listed |
| warnings about short events | 20 | the rest is one number |

The result gives for each program the most statements it ran in a cycle and in which cycle. This counts work, it is not a time in milliseconds:
the scan time of a real controller cannot be read from it.

## Refused

| Situation | Code |
| --- | --- |
| an event task | `NEEDS_RUNTIME` |
| a motor starter that is connected to the task while another task, or nobody, drives its coil | `NEEDS_RUNTIME` |
| a task without a program | `EMPTY_TASK` |

A tag that a program of another task writes gives the warning `OTHER_WRITER`: the run does not contain that program. Several tasks
with their own periods and priorities run in a [study of the whole CPU](controller-tasks.md). Watchdog and missed deadlines are WP-5.12.

## Evidence

| Claim | Test |
| --- | --- |
| order, dependent values, two writers, events at boundaries, by hand | `packages/py/qe_plc/tests/test_controller_runtime.py` |
| one program in a task equals the kind `scan`; the motor starter equals the frozen CC-6 engine | same file |
| stop and resume at every cycle; damaged checkpoints | same file |
| API and command line agree | `tests/integration/automation/test_study_api_and_command_line.py` |
| two programs in the browser, both orders, a fault to its line | `apps/web/e2e/automation/automation.spec.ts` |
