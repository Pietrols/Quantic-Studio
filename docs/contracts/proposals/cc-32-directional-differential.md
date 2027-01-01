# Proposal CC-32: direction, differential zones and thermal limits in the protection study

Status: **approved with WP-3.66 on 2026-12-31. Additions only.**

## Command `protection`

| Field | Meaning | Without it |
| --- | --- | --- |
| `devices[].direction` | looks forward or reverse, characteristic angle; or null | acts for both directions |
| `devices[].earth.direction` | the same, and which voltage it is compared with: residual or negative sequence | acts for both directions |
| `differentials[]` | zone around a line, transformer or terminal: pickup, two slopes with a corner, time, breaker | no zone |
| `withstands[]` | short-time current and seconds of a line or transformer | no thermal check |
| `faults[].side` | the fault is at the terminals of this winding, between the relay and the winding | a terminal or a line, as before |

`devices` may now be empty when there is at least one differential zone. The characteristic angle is the lag of the current behind the
voltage at the greatest sensitivity. In the words of the Alstom guide a phase relay with the 90-45 degree connection has 45 here, and
one with the 90-30 degree connection has 60.

## Result `study-result`

`relay_operations[].trips[].stage` may be `differential`; such a zone has one row per end. `relay_operations[].side` repeats the side of the fault.
