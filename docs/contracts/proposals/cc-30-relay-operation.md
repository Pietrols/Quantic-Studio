# Proposal CC-30: faults and earth elements in the protection study

Status: **approved with WP-3.64 on 2026-12-31. Additions only.** CC-25 to CC-29 are left for Phases 5 and 6.

## Command `protection`

| Field | Meaning | Without it |
| --- | --- | --- |
| `devices[].earth` | curve, setting, time setting and instantaneous element for the residual current 3 I0; or null | no earth element |
| `faults[]` | id, name, place, position, fault type, fault resistance | grading of the pairs only, as before |

`element_id` of a fault is a terminal or a line. On a line `position_percent` counts from the `from` end and lies between 0 and 100. At a
terminal it is null. A device may now also sit at a switch. The arc-flash study keeps its own rules.

## Result `study-result`

`relay_operations`, only for a protection study with faults. One entry per fault with its verdict, the clearing time and the trips. The drawing needs
them with element and side, which a table cannot carry.

| Verdict | Meaning |
| --- | --- |
| `selective` | only the nearest relays opened, and each relay behind them waits at least the needed margin |
| `margin_short` | only the nearest relays opened, but a relay behind them would follow too soon |
| `not_selective` | a relay opened although another one stands between it and the fault |
| `not_cleared` | the fault goes on after the last relay acted |
| `no_current` | no source reaches the place |

`order` 1 opens for this fault. Order 2 opens when all relays of order 1 fail, order 3 when those of order 2 fail as well.
