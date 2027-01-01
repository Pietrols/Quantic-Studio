# Automation studies: document, run and result (WP-5.03, WP-5.08)

A study runs one program instance of a CC-22 model, or all programs of one cyclic task together, over simulated time. It lives beside the network of a v1 project and uses the
same runs, events, cancel address and result store as the power and solar studies.

## The document `automation.json`

```json
{
  "schema_version": "1.0.0",
  "model": { "...": "CC-22 project, contracts/automation/project.schema.json" },
  "studies": [{
    "id": "start", "name": "Start and trip", "kind": "scan", "instance_id": "i1",
    "duration_ms": 1000, "detail_from_ms": 0,
    "events": [
      { "time_ms": 50, "target_id": "tag-start", "value": true },
      { "time_ms": 250, "target_id": "motor-1", "port": "overload_event", "value": true }
    ]
  }]
}
```

The envelope is checked in `qe_core.automation.study`, as `studies.json` of the power side is checked in Python. The model inside it
follows its contract. A document with errors cannot be saved. A program that does not compile, or a study that names something that is
gone, can be saved, because people save half-finished work. The check and the run refuse it and name the field.

| Field | Meaning |
| --- | --- |
| `kind` | `scan` runs one program alone, `controller` runs a whole task ([its rules](controller-runtime.md)), `resource` runs all tasks of a CPU ([its rules](controller-tasks.md)). Any other word is refused with `UNKNOWN_COMMAND` before an engine starts |
| `instance_id` | only for `scan`: the program instance; it must be in a cyclic task |
| `task_id` | only for `controller`: the cyclic task |
| `resource_id`, `costs` | only for `resource`: the CPU and the assumed execution times of its tasks |
| `limits` | only for `resource`, can be left out: [what the study watches](controller-limits.md) |
| `restarts`, `memory` | only for `resource`, can be left out: [restarts, and the kept values of another run](controller-restart.md) |
| `overrides` | for `controller` and `resource`, can be left out: [signals that the study holds at a value](controller-overrides.md) |
| `duration_ms` | simulated time. A part of a period needs a whole scan. At most 100,000 scans, counted for each program of a task |
| `detail_from_ms` | from this time each scan is kept with its working, up to about 16 MB |
| `events` | a new value from the first scan that starts at or after `time_ms` |

The target of an event is a tag, an open input (an input without a tag), or a motor starter with the port `overload_event` or
`overload_reset`. For `scan` an open input is named by the ID of the variable. A task can hold the same program twice, so for `controller`
and `resource` it is named by the ID of the running program, with the ID of the variable as `port`.

For `controller` and `resource` a target can also be an analog input channel: a raw value, a value in engineering units (`port` `value`), or whether new values arrive (`port` `updates`).
The tags of such a channel are then no targets. [What a channel does](controller-channels.md).

## Rules of a run of one program

1. An input that is connected to a tag starts with the initial value of the tag, or zero. An open input starts with its own initial value.
2. Inputs are read at the start of a scan, at $t_k = k\,T$. Outputs count from its end, $t_{k+1}$.
3. Every motor starter whose coil this program drives moves after the outputs, so its feedback arrives one scan later. A program can
   have several starters, for example forward and reverse. Their signals carry the ID of the process.
4. Refused with `NEEDS_RUNTIME`, because one program alone would give a wrong answer: an event task, a tag that the program both writes
   and reads, a motor starter whose coil this program does not drive, and a coil or feedback tag with a second writer. Apart from event tasks, the kind `controller` runs all of these when the programs share one task. The kind `resource` runs them all.
5. A tag that another program writes gives the warning `OTHER_WRITER`. The run does not contain that program.

## What comes back

| Situation | `lifecycle` | `convergence` | `valid_result` | Result |
| --- | --- | --- | --- | --- |
| every scan completed, or the whole time of a CPU simulated | `completed` | `converged` | true | whole |
| the program stopped with a fault, such as a division by zero | `completed` | `not_converged` | false | the scans before it, and the working of the scan that stopped |
| cancelled | `cancelled` | `not_evaluated` | false | none |
| time limit or a worker that broke | `failed` | `not_evaluated` | false | none |

For a program "converged" means that every scan asked for was completed, and for a CPU that its schedule reached the end of the study. Skipped releases do not change that; they are warnings. `limit_assessment` is `not_evaluated`,
because nothing is compared with a limit. Only a study of a CPU with `limits` says `passed` or `violated`.

The result names each signal with its first and last value and its number of changes. The trace holds the inputs of the run, the
changes and the detailed scans. A result of the kind `controller` also names the programs in their order, the work of each one, and
after a fault the program that stopped and those that had finished. Changes are kept up to about 8 MB; `kept_to_ms` says where the list of a signal ends, and the counts
stay complete. A structure or array with more than 64 values is shown by its size. A whole number beyond $2^{53}-1$ is a decimal
string, because a browser would round it.

## Identity of a calculation

The input hash covers the built programs with their line numbers, the order and links of the programs of a task, the events in engine values, period, duration, detail start, process
and engine. Renaming a tag, moving a symbol or renaming the study does not make a result stale. Changing a value, a time or the
program does. The API and `qe automation run` build the run with the same function (`qe_plc.run.prepare`), so both give the same hash.

A replay takes the inputs stored with a run, calculates again and compares every value, detailed scans included.

## Command line

```
qe automation check <project-folder>
qe automation run <project-folder> --study start --out out --report-format pdf
qe automation run <project-folder> --study start --expect start.expected.csv
```

Exit codes: 0 every scan completed, 1 the program stopped with a fault, 2 invalid input or a report that could not be written, 3 every scan
completed and the run differs from the expected sequence.

## Commissioning trace and expected sequence (WP-5.10)

The **commissioning trace** is a run as a table: CSV with `time_ms` and one column for each signal, one row for each moment at which a signal changed. A cell is
empty where the run kept no more changes. Two signals of one name carry their role behind it. The command line writes `commissioning.csv`, the API gives it with
`format=trace`, the page with "Commissioning trace (CSV)".

An **expected sequence** has the same form and is written before the run. Only the columns that matter are needed, in any order.

| Cell or line | Meaning |
| --- | --- |
| a value | holds from this time until the next value of the column |
| empty | as above |
| `-` | not checked from here on |
| column `note`, line that starts with `#` | for the reader |

Differences: a value at any time, also a change that the table does not have; a signal that the run does not have; a table that goes beyond the run. The first
difference of each signal is named. Texts and enumeration values must be equal, BOOL is TRUE or FALSE, reals agree within a relative 1e-6, about the seven digits that REAL
has (choice). Commas or semicolons separate cells. At most 100,000 rows (choice).
