# Proposal CC-18: planning studies and type libraries

Status: **built on the integration branch on 2026-12-30 with WP-3.34, WP-3.42 and WP-3.54. Decided by Claude under Peter's
instruction of 30 December to take decisions while he is away; for his review.**

| Contract | New | Used by |
| --- | --- | --- |
| `studies/capacitor-placement-command` | yes | WP-3.34 |
| `studies/battery-sizing-command` | yes | WP-3.34 |
| `power/type-library` | yes | WP-3.42 |
| `studies/study-result` | its `study` field allows `capacitor_placement` and `battery_sizing` | |

Stored networks, commands and results stay valid. No version changes.

## Choices worth knowing

- Both studies return the `study-result` of CC-9, like all plant studies.
- A battery does not need a network. It still runs on one, so project, study case and report work as for every other study.
- Prices, curves and factors are always in the command. We ship none, because we have no source for them.
- A library has one frequency. `GET /api/v1/libraries?frequency_hz=50` gives the types converted to the frequency of the grid.
- A project never points at the library. It gets a copy, so a later library cannot change an old study.
