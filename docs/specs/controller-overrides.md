# Overrides, signal list and task monitor (WP-5.15)

## Overrides of a study

A study of a task (`controller`) or of a CPU (`resource`) can hold signals at a value. Explained from the beginning: `docs/learning/commissioning-overrides-and-task-monitor.md`.

```json
"overrides": [
  { "target_id": "tag-contactor", "value": true, "from_ms": 2000, "until_ms": 3000 },
  { "target_id": "run-pump", "port": "pump-start", "value": false, "from_ms": 0 }
]
```

| Field | Meaning |
| --- | --- |
| `target_id` | a tag that a program of the run uses, or that starts a task. With `port`: the running program, and the variable of an input or output without a tag |
| `value` | a value of its type |
| `from_ms`, `until_ms` | it acts from the first time on and not any more at the last one. Without `until_ms` it acts to the end of the study |

At most 100. A study without the field, or with an empty list, gives the same result and the same hash as before.

### Rules

1. **Task.** An override acts in every scan whose start lies in its time. The value is written after the inputs were read and again after the last program, as in the
   [debugger](plc-debugger.md). Between these two moments a program can write something else, and programs after it in the same scan see that.
2. **CPU.** It acts from the very moment. Whatever a task, an event, a channel or a motor starter gives the tag meanwhile does not get there. A run that began before goes on with the copy that it took at its start.
3. **At the end** a tag that only the outside gives shows at once what is outside then. A tag that a program writes keeps the value until the next time it is written (choice).
4. A held coil moves the motor starter. A held feedback does not. A held trigger tag starts its event task at the edge.
5. A restart does not release anything (choice; the help pages of ABB Automation Builder name this as the usual setting, F1 in the sources of the debugger).
6. Of events, overrides and a switch-on at one moment the events come first, then the overrides.

### What the result says

`overrides`, one row for each: when it was asked for, when it acted (`acted_from_ms`, `acted_until_ms`), how often something else was wanted (`differed`) and since when. In a study of a task `differed` counts scans, in a study of
a CPU it counts how often something gave the tag another value. The remark `OVERRIDDEN` stands in every such result, the chart marks the times, and the report has the table before all results. `OVERRIDE_NEVER` names one that fell between two scans.

### Refused by name

`OVERRIDE_TARGET` (no such place in this run), `OVERRIDE_VALUE` (does not fit its type), `OVERRIDE_TIME` (begins after the study), `OVERRIDE_TWICE` (two hold one place at the same time). The relay of a motor starter is no tag: give it an event.
A study of one program alone has no overrides, because it gives all inputs itself.

## Signal list

Page "Controllers and tags", for each controller. It is made from the model at every change and stored nowhere.

| Column | Taken from |
| --- | --- |
| comes from | input channels, quality of a channel, outputs of programs, feedback and overload of a motor starter |
| goes to | inputs of programs, tasks that it starts, output channels, coils |
| field device | the devices that name the tag |

Remarks: *several sources* (a conflict; the check and the run name it too), *no source* (only a study gives it a value), *nothing uses it*, *not used*. Wrong types, such as an analog channel on a BOOL tag or a device on a
number, are errors of the document and are named at their place (`CHANNEL_TYPE`, `WIRING_TYPE`).

A **field device** is a name for contacts and lamps, with their BOOL tags. It changes nothing in a calculation.

## Task monitor

Below the chart of a CPU study: the state of every task at a chosen moment, read from the schedule of the result.

| State | Meaning |
| --- | --- |
| runs | it has the CPU |
| interrupted | it has begun, and a more urgent task has the CPU |
| waits | released, and not begun |
| idle | not released. *Since* is the end of its last run |
| controller off | stopped or switched off |
| not kept | the schedule of this task is not listed so far |

*Waiting releases* are those behind the present run. Of two things at one moment the later one counts: a run that ends at 20 ms has ended at 20 ms. The load is the time in which any task had the CPU, divided by the simulated time. All of it
rests on the execution times that you assumed.

From a moment one can add a restart or an override to a **new** study. The one that gave the result is not changed.
