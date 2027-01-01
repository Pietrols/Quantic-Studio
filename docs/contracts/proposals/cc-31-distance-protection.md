# Proposal CC-31: distance elements in the protection study

Status: **approved with WP-3.65 on 2026-12-31. Additions only.**

## Command `protection`

| Field | Meaning | Without it |
| --- | --- | --- |
| `devices[].distance` | line angle, residual compensation k0, up to five zones with direction, reach in primary ohm and time; or null | no distance element |
| `curve`, `pickup_a`, `time_setting` | may now be null, all three together, when the relay has an earth or a distance element | as before |

k0 = (Z0 - Z1) / (3 Z1), so an earth loop measures V / (I + k0 3 I0). Zone 1 is the first in the list. Pairs still compare overcurrent curves
only; a distance relay is judged with faults.

## Result `study-result`

- `relay_operations[].trips[].stage` may be `zone_1` to `zone_5`.
- A chart may say `equal: true`, for an R-X diagram whose circles must be round, and a series `points: true` for single points.
