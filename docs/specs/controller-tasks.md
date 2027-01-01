# Several tasks on one controller (WP-5.11)

A study of the kind `resource` runs all tasks of one controller CPU in simulated time: cyclic and event tasks, by their priority, over
shared tags. Code: `qe_plc/schedule.py` (the CPU) and `qe_plc/resource.py` (the study). How the programs of **one** task work together is
in [controller-runtime.md](controller-runtime.md) and stays the same inside each task.

It is a study tool. It is no real-time controller and no safety controller, and no conformance with IEC 61131-3 is claimed.

## The study

| Field | Meaning |
| --- | --- |
| `resource_id` | the CPU, a `resource` of a controller in the model |
| `costs` | for each task that needs time: `task_id`, `run_us` (each run, 0 to 60,000,000 us) and `statement_ns` (each executed statement, 0 to 1,000,000 ns) |
| `duration_ms`, `detail_from_ms`, `events` | as in every automation study |

Every executed statement counts as one, and so does every turn of a loop: `FOR` with 5 turns of one statement is $1 + 5 \cdot 2 = 11$. A run with $n$ executed statements needs $C = c_{run} + n\,c_{statement}$. **These times are assumptions of the user.** The time of a real
controller depends on its hardware, firmware and compiler, and nothing here estimates it. A task that is not in `costs` needs no time:
it ends at the moment when it starts, and the study shows the logic alone. Inside, time is a whole number of nanoseconds, so no rounding
can change an order.

## Rules

Sources M1 to M7 are in `docs/sources/entries/plc-multitasking-pages-2026-12-31.yaml`. "(choice)" marks a rule of our own.

| Rule | Source |
| --- | --- |
| One CPU. The most urgent released task runs. Priority 0 is the most urgent, 31 the least | M1, M5 |
| A more urgent task interrupts. The interrupted one goes on later where it stood | M5 |
| Among equal priorities the task that was released first runs, and it is not interrupted | M1. Some products give equal tasks slices of time instead (M6); that is not modelled |
| Released at the same time with equal priority: the order in the project | (choice) |
| A cyclic task is released at $0, T, 2T, \dots$ | (choice): all start together, which is also the worst case of M7 |
| An event task is released when its tag goes from FALSE to TRUE, at that moment | the edge: M3. At that moment, not at the next refresh of the inputs: (choice), see M4 |
| A release while the last run of the task has not ended has no run of its own. It is counted | M6 |
| A task copies the tags that it reads when it **starts** | M2 |
| Its outputs reach the tags when it **ends**, all together | M2. Inside a task a later program sees them at once, as in WP-5.08 |
| A motor starter moves when the task that drives its coil ends. Its feedback is a tag for all tasks from then on | (choice) |
| Timers of a task read the clock when it starts, in whole milliseconds | (choice) |

At one moment the order is (choice): the running task ends and gives its outputs; events from outside; releases of cyclic tasks, in project
order; then the most urgent task gets the CPU. So a task that is released at the moment when another one ends reads the new values.

### One difference to the kind `controller`

There, outputs count one period after the start of a scan. Here, they count when the task ends, because the end is known. A CPU with
one cyclic task and no execution time therefore gives the same values scan by scan, but a signal changes one period earlier in the chart.

## What the result says

For each task: releases, runs, skipped releases, interrupted runs, the worst response time and when it happened, the longest wait and the longest run.

- **Response time** $R$ = end minus release.
- **Load** = time of the CPU spent on tasks, divided by the simulated time.
- The **schedule** lists each run: release, start, end, statements, and the pieces of time on the CPU. A run gets its number when it ends.

For cyclic tasks with $R \le T$ that are released together, the worst response time follows an equation of Joseph and Pandya (M7):

$$R_i = C_i + \sum_{j \in hp(i)} \left\lceil \frac{R_i}{T_j} \right\rceil C_j$$

with $hp(i)$ the tasks that are more urgent than $i$. A test solves it for random task sets and compares the simulated worst case.
The simulated value of a study is the worst one **that happened in this study**. It is no proof for other events or longer times.

## What it warns about

| Code | Meaning |
| --- | --- |
| `RELEASE_SKIPPED` | a task was released again before its run had ended |
| `CHANGED_WHILE_INTERRUPTED` | another task gave a new value to a tag that an interrupted task had read. Here the interrupted task keeps its copy. A controller without such a copy can calculate with the old value first and the new one later. Changes from outside the CPU are not listed |
| `SEVERAL_WRITERS` | several programs write one tag. The one that ended last wins here |
| `EVENT_TOO_SHORT` | a value from outside was replaced before any task that reads it started |
| `EVENT_TOO_LATE` | an event at or after the end of the study |
| `MORE_REMARKS` | the list of remarks was cut; the number of the rest is given |

The messages come in the order of the time when each thing happened first. A finding of the study is no finding about a real controller. It shows what can happen with the assumed times.

## What stops or is refused

| Code | When |
| --- | --- |
| a fault of a program | the controller stops when the run would have ended. More urgent tasks go on until then. Nothing of the broken run counts |
| `EVENT_LOOP` | more than 1,000 task runs at one moment: tasks that release each other without an end |
| `RUN_LIMIT` | more than 100,000 program runs. A run of a task without a program counts as one |
| `NEEDS_RUNTIME` | programs of several tasks write the coil of one motor starter |
| `EMPTY_TASK` | no program runs on the CPU |
| `MISSING_LINK`, `EVENT_TARGET`, `EVENT_VALUE` | the study names something that is gone, that nobody reads, or a value of a wrong type |

After a stop the result has `status: stopped` and `valid_result: false`.

Kept are 2,000 lines of the schedule, about 16 MB of detailed runs and about 8 MB of changes. `listed_to_ms` says for each task when its first run
that is missing in the list was released. Counts, load and worst times cover all runs.

A study can also switch the controller off and on: [controller-restart.md](controller-restart.md).

## Not modelled

- Several CPUs or cores, and communication between controllers.
- Time slices among equal priorities.
- Interruption in the middle of reading or writing shared tags, and time that the operating system or the bus needs.
- Jitter of releases.
- Deadlines, budget, watchdog and an event queue belong to a study with [limits](controller-limits.md). Without them the watchdog time of a task is not used.
- The debugger walks through one task, not through a CPU.

## Evidence

| Claim | Test |
| --- | --- |
| schedules by hand: interruption, equal priority, simultaneous and skipped releases, an event inside a run | `packages/py/qe_plc/tests/test_resource.py` |
| random task sets equal an independent simulation in steps of time; the response-time equation | same file |
| one task without execution time equals the kind `controller` | same file |
| shared values before, during and after a run, two writers, feedback read by another task | same file |
| a worked project: 16 pulses counted, and 9 when the slow task is more urgent | `tests/integration/automation/test_example_project.py` |
| API and command line agree; reports of a fault and of an event loop | `tests/integration/automation/test_study_api_and_command_line.py` |
| schedule in the browser, a changed priority | `apps/web/e2e/automation/automation.spec.ts` |
