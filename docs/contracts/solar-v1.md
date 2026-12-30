# Solar contracts, version 1.0.0

Proposal CC-21. Status: **built on `build/phase4-solar-workbench` on 2026-12-30. Decided by Claude, to whom Peter gave Phase 4; for his review.**

| Schema | File in a project | Holds |
|---|---|---|
| `pv/solar` | `solar.json` | site, modules, inverters, designs, conditions, operations, studies |
| `pv/solar-weather` | `solar/<id>.json` | means over equal intervals; `start_utc` is the start of the first |
| `pv/solar-profile` | `solar/<id>.json` | demand over equal intervals |
| `pv/solar-picture` | `solar/<id>.json` | picture below the plan |
| `pv/solar-result` | `results/solar.<study>/<run>.json` and `.trace.json` | tables in the first file, hours and drawing in the second |
| `pv/solar-series` | `results/series.<study>/<run>.json` | one study for several values of one setting |

- Plan: metres, x to the east, y to the north. Azimuth clockwise from north, in the direction the modules look to.
- A study names one design, one set of conditions, one weather file and perhaps one operation. Its hash holds only what decides the result:
  names of studies, the picture and other designs do not make a result old.
- Files are written once. A changed file gets a new id.
- Rules that a schema cannot express are in `qe_core/solar.py`.
- The contracts of Phase 2 (`pv/site`, `pv/yield-request`, `pv/yield-result`) stay as they are.
