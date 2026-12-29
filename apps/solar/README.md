# Quantic Studio Solar | M4.0 through M4.3 preview

Isolated development against the [Phase 4 proposal](https://github.com/Pietrols/Quantic-Studio/pull/90) at power baseline `d510d0f`. No shared API, schema, shell or power changes. This is an engineering screening prototype. Its handoff creates no network case and gives no electrical compliance verdict.

## Run from the repository root

Use the repository Python environment with all workspace packages installed. No weather service or credentials are required.

```sh
uv sync --all-packages
uv run --all-packages python -m apps.solar
```

Open **http://127.0.0.1:8766/**. Run the Copperbelt teaching case, clone it, edit the selected string tilt, then run again. Use the comparison PDF and inspect the interval ledger. Select peak export, enter a terminal and revision, then preview the net injection. The terminal and revision are user labels pending Phase 3 validation.

The data in [demo.json](demo.json) are original fictional exercise values released under CC0-1.0. They are not a mine, actual equipment, a forecast or recommended engineering values. New design clears the layout and series but retains example site and equipment fields. Replace these, the ratings source and the resource metadata before interpreting results. Saving downloads project inputs. Reopen and rerun to recover results. Export reports before leaving the session. The API retains at most six jobs in memory and accepts two concurrent studies. A later job can expire a previous download.

```sh
uv run --all-packages python -m apps.solar apps/solar/demo.json --out /tmp/solar-study
uv run --all-packages python -m apps.solar solar-project.json --variant design2 --out /tmp/solar-study
uv run --all-packages python -m apps.solar.legacy examples/pv/fixed_tilt --out /tmp/cc5.json
uv run --all-packages python -m apps.solar.legacy /tmp/cc5.json
```

The legacy command archives the three input files with their original bytes, hashes, missing design inputs and covered-period energy. The archive is for local replay only. It cannot be opened as a completed Phase 4 design. Never archive material without local storage rights. The CLI creates a new run directory and refuses to overwrite it.

## Input and accounting

Supply contiguous half-open intervals with offsets. Use this CSV header and replace the fictional sample. Demand and critical load must both be means in kW or both use the corresponding `_kwh` columns for interval energy. Irradiances are interval means. Grid state is 1 when available and 0 during an outage. Align demand and weather before import. File import resets the permission fields. For pasted edits, verify the source and permissions manually. Local hashes identify the decoded CSV text and canonical records. They do not establish ownership.

```csv
start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c,demand_kw,critical_kw,grid
2024-02-29T11:00+02:00,2024-02-29T12:00+02:00,900,800,180,25,2,1,1
```

- Use up to 40,000 rows, 100 strings, 500,000 row-string pairs and 8 million CSV characters within the 10 MB request limit. No silent resampling or imputation. The reporting timezone determines calendar boundaries. An incomplete local calendar never gets annual yield.
- SPA at interval midpoint, isotropic sky and ground, supplied beam and spectral fractions, soiling, Ross steady target, PVWatts DC. See [CC-5 sources](../../docs/sources/entries/pv-cc5-contracts.yaml) and the pinned pvlib implementation. A first-order thermal option integrates a constant target per interval. The difference from equilibrium decays by exp(-duration/time constant). Use the exact interval mean for DC and carry the end temperature forward.
- Each rectangle represents a whole series string. The first design supports one module type and one physical inverter. Geometry uses metres east and south from the upper left. Azimuth is clockwise from north. Check supplied cold open-circuit and hot/cold tracking voltages and aggregate maximum current by MPPT. Operating current is DC watts divided by the supplied series operating voltage. Resistive loss is current squared times the two-conductor resistance including rise. Constant conversion efficiency applies once to net DC before one shared AC ceiling.
- Potential AC precedes grid outages. A grid outage disconnects all generation and auxiliary load. All mine demand becomes unmet. When online, subtract the transformer fraction, then auxiliary and mine loads. Positive remainder feeds export up to the meter limit. For kVA use the supplied power factor. Remaining excess is curtailed at the meter. Grid imports cover deficits. Avoided imports equal served demand less actual imports and may be negative. Never add self-use to served demand.
- Compare only matching site, resource, series and meter bases. Reported AC and specific yield are potential quantities. The operating point is mean net active injection at the delivery meter, positive for export, divided by 1,000 for MW. Reactive power is unknown. Do not combine the net injection with a second copy of the same demand.

## Review gates still open

| Gate | Working in isolation | Required before sign-off |
| --- | --- | --- |
| M4.0 | Hashed resource checks, calendar splits, legacy archive and replay | Adopt shared versioned schemas, generated types, general migration and asset mappings. |
| M4.1 | Editable designs, clone and undo, bounded jobs, comparison, diagrams and reports | Integrate shared job registry, durable run history and shell. Qualify incidence-angle and spectral models beyond supplied factors. |
| M4.2 | Rectangular footprints and exclusions, voltage/current checks, thermal lag, DC wiring, shared clipping | Add arbitrary polygons, automatic row fill and detailed module placement, catalogue revisions, measured I-V curves, detailed MPPT and inverter response, AC routes and transformer no-load losses. |
| M4.3 | Chronological aligned loads and outages, export constraints, comparisons, active power preview | Add independently timestamped meter inputs, critical-circuit allocation, verified terminal and reactive mappings, derived scenarios, stale checks and power-result links after Phase 3 acceptance. |

## Reproduce the checks

```sh
uv run --all-packages python -m pytest -q apps/solar/tests
uv run --all-packages python -m pytest -q packages/py/qe_pv tests/integration/pv
uv run ruff check apps/solar
# After the repository web dependencies and Chromium are installed
cd apps/solar
NODE_PATH="$PWD/../web/node_modules" uv run --all-packages node ../web/node_modules/@playwright/test/cli.js test -c playwright.config.ts
```

Use SOLAR_CHROMIUM for an installed alternate Chromium executable. The development run used Node 26 and local Chromium. The original Python PV suite passed 15 tests, the original web suite passed four PV unit tests and one PV browser journey. The separate solar suite passed 26 Python checks and two browser journeys. The hourly synthetic production reference uses independent arithmetic for a horizontal diffuse-only case including a daily outage. A separate leap-year case tests coverage. These are synthetic and regression results only. No measured site validation, commercial-product comparison or live equipment testing was performed.
