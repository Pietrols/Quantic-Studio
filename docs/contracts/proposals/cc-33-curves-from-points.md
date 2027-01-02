# Proposal CC-33: curves from data sheet points, and currents that must pass

Status: **approved with WP-3.68 on 2027-01-01. Additions only.**

| Field of the command `protection` | Meaning | Without it |
| --- | --- | --- |
| `curve: "points"` with `points[]` | the curve is typed from a data sheet, in the phase and the earth element; `pickup_a` and `time_setting` are then null | formula curves, as before |
| `clearing_points[]` | slow edge: total clearing of a fuse, latest opening of a breaker band | one line |
| `must_pass[]` | name, element, side and points: this current flows this long without a fault | no check |
| `must_pass[].flows`, `residual_a`, `other_side` | direction at the given side, residual current that comes with it, and what leaves at the other side: `same_power` or `nothing` | the check of directional and earth elements and of differential zones stays open |
| `differentials[].inrush_restraint` | the relay blocks or restrains on the harmonics of an inrush; stated, not calculated | no restraint |

Between two points the line is straight on logarithmic scales. Below the first point the device never acts. Above the last one the last time goes on, and
the study says so when a current gets there.

Between the first point of the fast edge and the first one of the slow edge the device may act, and nothing in the data says that the current stops. Then
`relay_operations[].trips[].open_s` is null, the device clears nothing in the study, and the check stays open.

`limits_checked` is false as soon as one check stays open, also when no limit is exceeded. The messages that begin with "Not verified" name them.
