# Proposal CC-33: curves from data sheet points, and currents that must pass

Status: **approved with WP-3.68 on 2027-01-01. Additions only.**

| Field of the command `protection` | Meaning | Without it |
| --- | --- | --- |
| `curve: "points"` with `points[]` | the curve is typed from a data sheet, in the phase and the earth element; `pickup_a` and `time_setting` are then null | formula curves, as before |
| `clearing_points[]` | slow edge: total clearing of a fuse, latest opening of a breaker band | one line |
| `must_pass[]` | name, element, side and points: this current flows this long without a fault | no check |

Between two points the line is straight on logarithmic scales. Below the first point the device never acts. Above the last one the last time goes on, and
the study says so when a current gets there. The result keeps its form.
