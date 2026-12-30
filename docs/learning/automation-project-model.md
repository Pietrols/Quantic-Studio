# The automation project model

You know a PLC on site as one box. In software it is easier to manage as five separate things, because they change for
different reasons.

| Thing | Question it answers | Changes when |
| --- | --- | --- |
| Controller | Which machine? | you replace the hardware |
| Resource | Which processor in it? | you add a CPU |
| Task | How often, and how urgent? | the process needs a faster reaction |
| Program | What is the logic? | the process changes |
| I/O channel | Which terminal? | an electrician moves a wire |

A **tag** joins them: it is a named value inside a resource. The channel writes the tag, the program reads it.

```
terminal DI0 --> tag StartPB --> program input Start --> logic --> program output Run --> tag PumpRun --> terminal DO0
             channel         connection                                      connection             channel
```

## Why not use the tag directly in the program?

Take two identical pumps. With direct tags you copy the program and change every name, and later you fix a fault in one copy
and forget the other. With connections you write `PumpControl` once and make two **instances**:

| Instance | Start | Run |
| --- | --- | --- |
| Pump1 | tag `P1_Start` | tag `P1_Run` |
| Pump2 | tag `P2_Start` | tag `P2_Run` |

One program, two sets of memory, two sets of wires.

## Why every element has an ID

A name is for people and may change. If a drawing, a report or an alarm refers to `Motor1` and you rename it, the link breaks.
So links use an ID that never changes, and the name is free. This is the same reason a mine gives a pump an asset number.

## Task timing

For a cyclic task of period $T$, an input that changes just after it was read waits almost a whole period to be seen, and the
output is written at the end of the scan that sees it. In this model the worst reaction is therefore

$$t_{max} = 2T$$

A 20 ms task reacts within 40 ms. If a guard must stop a machine in 30 ms, this task is too slow, whatever the logic says.

## The capability profile

A real controller family supports a certain list of types and blocks. The profile is that list, with a name and a version. A
program that needs more is refused when it is built, not on the day it runs. `quantic-st-0.1` is the profile of the engine
from Phase 2.

## Moving old projects

`migrate_plc_model` splits an old model into these parts. It works on a copy and stores the fingerprint (SHA-256) of the
original. We checked it in the strictest way available: old model, to new project, back to old model gives exactly the same
file content, and the frozen runs give exactly the same results.

## Try it

```python
import json
from qe_core.automation import migrate_plc_model, validate_project

model = json.load(open("examples/plc/motor_starter/starter.json"))
project = migrate_plc_model(model).value
project["controllers"][0]["resources"][0]["program_instances"][0]["task_id"] = "wrong"
for d in validate_project(project):
    print(d.code, d.element_ref, d.message)
```

It names the instance and the field `task_id`. That is the rule for the whole phase: an error says where it is.
