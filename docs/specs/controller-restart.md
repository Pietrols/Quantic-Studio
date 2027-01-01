# Restart and kept values (WP-5.13)

A study of all tasks of a CPU ([controller-tasks.md](controller-tasks.md)) can switch the controller off and on. Code: `qe_plc/schedule.py`
(`switch_off`, `switch_on`), `qe_plc/memory.py` (what is kept) and `qe_plc/resource.py` (the study).

It is a study tool. Whether a real controller keeps a value depends on its memory, its battery and its settings. Nothing here is a claim about one.

## The study

| Field | Meaning |
| --- | --- |
| `restarts` | up to 100 rows, in the order of time: `time_ms` (off), `mode` (`warm` or `cold`), `off_ms` (0: on again at once) |
| `memory` | the kept values of another run. The study then begins as after a warm restart |

Both can be left out. **A study without them gives the same result as before this package.** With one of them, also with an empty list, the result has `restarts`,
`stops` and `memory`.

Which values are kept is said in the model with `retain` (CC-22), at a tag or at a variable of a program or function block.

## Rules

Sources S1 to S6 are in `docs/sources/entries/plc-restart-pages-2027-01-01.yaml`. "(choice)" marks a rule of our own.

| Rule | Source |
| --- | --- |
| **Warm**: variables and tags marked `retain` keep their values, all others get their start values | S1, S2, S4 |
| **Cold**: all get their start values | S1, S5 |
| A power failure is modelled as a warm restart with a time off | S3 |
| `retain` at an instance of a block keeps everything inside it, a timer with its state too. In a block that is not marked, its own marked variables are kept | (choice) |
| Runs that have not ended, and releases that wait, are gone | (choice) |
| Of a run that was cut nothing counts, also not for kept variables: they have the values from the last completed run of their task | (choice). Real controllers can keep a half finished state |
| Cyclic tasks are released at the moment when the controller is on again, then every period from there | (choice) |
| The clock of kept timers stands while the controller does not run | (choice) |
| The contactors of motor starters open when the controller is switched off. An overload relay stays as it is | the coil has no voltage |
| Values from outside go on. A task that starts after the restart reads the present ones | (choice) |
| An edge that comes while the controller does not run starts no event task. A trigger that is already TRUE when it starts is no edge | (choice) |
| A tag that a program writes shows its start value, or its kept one, from the moment when the controller is switched off | (choice) |
| A tag that is written from outside only cannot be kept; its value is in the field | (choice) |

At one moment the order is (choice): the running task ends; off; events from outside; on; releases; the most urgent task gets the CPU. So a run that ends at the
moment of the restart still counts, and a restart without a time off reads events of the same moment.

### After a stop

A fault or a watchdog stops the controller. When the study has a later restart, the controller waits for it with its tags unchanged, and `stops` holds the
row that is otherwise in `stopped`, with the restart in `until_ms`. Its message is then a warning, because the study goes on. Without a later restart
everything is as before: `status: stopped`, an error, and `valid_result: false`. A watchdog that acted violates the limits in both cases.

A warm restart brings back the values that led to the fault. A cold one does not.

### Motors

When a contactor was closed before the controller was switched off and closes again in the first run after it, the result names it in `motors` and warns with
`MOTOR_RESTARTS`. The cause can be a kept output, or a switch that is still on.

## Kept values as a document

`memory` of a result, and of a study:

```json
{
  "memory_version": "1.0.0", "source": "Pump, until 3000 ms",
  "tags": [{"id": "t-total", "name": "TotalWater", "type": "REAL", "value": 0.34}],
  "programs": [{"instance_id": "run-pump", "values": [
    {"path": "Total", "type": "REAL", "value": 0.34},
    {"path": "Delay", "type": "TON", "state": {"block": {}, "given": {}}}]}]
}
```

- `path` names the place in the running program: `Hours`, `Pump1.Hours`, `Pumps[2].Hours`. Names count without capitals.
- A function block of the project with kept values inside has a row with only its `path` and `type`, before the rows inside it. When the block has another type
  now, or its row is missing, nothing inside it is taken, also not under equal names.
- A value with a structure inside has a `shape`: the types of its fields, also of structures in structures and in arrays. A structure can keep its name while a field
  becomes a `TIME` instead of an `INT`, and both are stored as a number. So every field is compared by name and type.
- A timer has in its `state` when it was started, in milliseconds before the end of the run: `"start": -20` was 20 ms ago. So a document does not depend on the
  time of any study, and studies can follow each other without an end. A start longer ago than the longest `TIME` counts as that long ago, which changes
  nothing, because the elapsed time of a timer ends at its `PT`. A start after the end is refused for that timer with `KEPT_TYPE`.
- Whole numbers beyond 9007199254740991 are decimal strings, as everywhere in a project.
- Exactly this form and version `1.0.0` is read. Another version is refused with `MEMORY_VERSION`, any other form with `SCHEMA_INVALID`.
  At most 4,000,000 characters. When a run keeps more, its `memory` is empty and the result says `KEPT_TOO_MANY`; restarts inside the study still keep all.

A changed program takes what still fits. This is the only migration, and every place that did not fit is named:

| Code | When | What happens |
| --- | --- | --- |
| `KEPT_NEW` | a marked variable or tag has no kept value, for example a new or renamed one | start value |
| `KEPT_GONE` | a kept value has no place any more | not used |
| `KEPT_TYPE` | another type, another block, or a value that does not fit | start value |

A structure takes each field that still has the same name and type. A new field, or one of another type, keeps the start value that its variable gives it, and
the result names it, such as `Point.Z`. Tags are found by their ID, running programs by the ID of the instance,
variables by their path.

## Codes

| Code | Severity | Meaning |
| --- | --- | --- |
| `RESTART_TIME` | refused | a restart outside the study, or before the one before it has ended |
| `RETAIN_SHORT` | warning | a kept tag is written by a program from a variable that is not kept, so the kept value lasts only until the first run ends |
| `MOTOR_RESTARTS` | warning | see above |
| `EVENT_WHILE_OFF` | warning | an edge that would have started a task came while the controller did not run |
| `KEPT_NEW`, `KEPT_GONE`, `KEPT_TYPE`, `KEPT_TOO_MANY` | warning | see above |

## Not modelled

- PERSISTENT variables, which some products keep through a download.
- The time that a real controller needs to start, unless you put it into `off_ms`.
- Memory that is worn out, a missing battery, or a limit of retained memory.
- A start-up program that runs once.
- Restarts in a study of one program or one task. Take a study of all tasks.

## Evidence

| Claim | Test |
| --- | --- |
| kept and not kept: counter, timer, edge, blocks, array, structure, tags, two copies of a program; off in a run, at its end, with waiting tasks and a queue; events while off; after a fault and a watchdog; motors | `packages/py/qe_plc/tests/test_restart.py` |
| 150 random sets with restarts equal an independent simulation in steps of time | same file |
| a study that begins with kept values goes on like the restarted run; changed programs; 600 damaged documents | same file |
| without restarts the result is the same, value by value | same file |
| a worked project | `tests/integration/automation/test_example_project.py` |
| API, command line, report | `tests/integration/automation/test_study_api_and_command_line.py` |
| in the browser | `apps/web/e2e/automation/automation.spec.ts` |
