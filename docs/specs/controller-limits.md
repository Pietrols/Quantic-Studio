# Limits of tasks: deadline, budget, watchdog and event queue (WP-5.12)

A study of all tasks of a CPU ([controller-tasks.md](controller-tasks.md)) can also watch them. It then has the field `limits`. Code:
`qe_plc/schedule.py` (queue, watchdog) and `qe_plc/resource.py` (what is counted).

**Everything here is calculated from assumed execution times. It is no guarantee about a real controller and no safety function.** The
watchdog of this study is a simulated one. It protects nothing.

## The study

`limits` is a list with at most one row for each task. An empty list watches all tasks with the defaults. **Without the field nothing is
watched**, also not the watchdog times of the model, and the result is the same as before this package.

| Field of a row | Meaning | When it is left out |
| --- | --- | --- |
| `task_id` | the task | needed |
| `deadline_ms` | 1 to 1,000,000 ms from the release of a run to its end | a cyclic task: its period. An event task: no deadline |
| `budget_us` | 1 to 60,000,000 us on the CPU for one run | no budget |
| `queue` | 0 to 100 releases of an event task that can wait | 0 |

The watchdog time is `watchdog_ms` of the task in the model (CC-22), because it is a setting of the controller. A deadline, a budget and the queue
are questions of the study.

## Rules

Sources W1 to W6 are in `docs/sources/entries/plc-limit-pages-2026-12-31.yaml`. "(choice)" marks a rule of our own.

| Rule | Source |
| --- | --- |
| **Deadline** $D$: a run that was released at $r$ is late when it has not ended at $r + D$. Ending at that moment is in time | (choice) |
| Lateness changes nothing in the schedule | (choice) |
| **Budget** $B$: a run is over it when $C > B$, with $C$ its time on the CPU. Interruptions do not count. It changes nothing in the schedule | (choice) |
| **Watchdog** $W$: a run that started at $s$ and has not ended at $s + W$ stops the controller at $s + W$, with all tasks | start to end: W4. All tasks stop: W1 |
| Time in which the task is interrupted counts for the watchdog | W4, and the examples of W2 |
| Time before the start does not count for the watchdog. A task that never gets the CPU is found by its deadline | (choice) |
| The first overrun acts. A sensitivity (W3) is not modelled | (choice) |
| Ending at $s + W$ is in time. A fault of the program at that moment is a fault | (choice) |
| When the times of several tasks are over at one moment, the more urgent task is named | (choice) |
| **Queue**: a release that comes while its event task still runs waits, up to `queue` of them. More are lost and counted | W6 |
| The queue is first in, first out. The next one is released when the run ends, before the outputs of this run can cause new releases | (choice) |
| A waiting release keeps its time. Its response time counts from there, and among equal priorities it counts as waiting since then | (choice) |
| A cyclic task has no queue | (choice). Two late runs in a row would use the same inputs and make the next one late too |

## What the result says

`limits.tasks` has a row for each task: the limits, and

| Field | Meaning |
| --- | --- |
| `missed`, `first_missed_ms` | runs that were late, and the moment when the first deadline passed |
| `margin_ms` | the smallest $D - R$ of all runs, negative when a run was late. After a stop it can be worse than this number |
| `over_budget`, `first_over_ms` | runs over the budget, and the end of the first one |
| `longest_elapsed_ms` | the longest time from the start of a run to its end, to compare with the watchdog |
| `most_queued` | the most releases that waited at one time |
| `lost`, `first_lost_ms` | releases without a run. They are not counted as missed deadlines |

`limits.kept` is false when a deadline was missed, a budget exceeded, a release lost, or a watchdog acted. In the envelope `limit_assessment` is
`passed`, `violated`, or `not_evaluated` for a study without limits. A violated limit does not make a result invalid: the schedule was calculated to its end.
Only a stop does (`valid_result: false`).

At the end of a study a run that has not ended is late only if its deadline has passed by then. Nothing is said about later.

| Code | Severity | Meaning |
| --- | --- | --- |
| `DEADLINE_MISSED` | warning | runs that were late |
| `OVER_BUDGET` | warning | runs over their budget |
| `RELEASE_SKIPPED` | warning | lost releases, and whether a queue was full |
| `WATCHDOG` | error | the watchdog stopped the controller |
| `QUEUE_KIND` | error, refused | a queue for a cyclic task |

Messages come in the order of the time when each thing happened first, then in the order of the tasks in the project. A stop is last. The order of the
rows in `limits` changes nothing.

## Not modelled

- What outputs do when a watchdog acts. On real hardware this is a setting of the output cards. Here the tags keep their last value.
- A restart after a stop belongs to a study with [restarts](controller-restart.md).
- A handler program that runs when a deadline is missed or a watchdog acts.
- A watchdog in hardware, and one between controllers.

## Evidence

| Claim | Test |
| --- | --- |
| deadline, budget, watchdog in the run, in an interruption, at the end of the run, before and after a fault; queue fills, overflows, empties; an own edge comes last | `packages/py/qe_plc/tests/test_limits.py` |
| 200 random sets with queues and watchdogs equal an independent simulation in steps of time | same file |
| a study without limits gives the same result, value by value; one order of messages | same file |
| cancelling, the envelope, the report | `packages/py/qe_api/tests/v1/test_api_automation.py` |
| command line and API agree | `tests/integration/automation/test_study_api_and_command_line.py` |
| a worked project | `tests/integration/automation/test_example_project.py` |
| in the browser | `apps/web/e2e/automation/automation.spec.ts` |
