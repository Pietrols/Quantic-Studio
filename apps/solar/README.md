# Quantic Studio Solar | M4.0 through M4.6 screening preview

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

Supply contiguous half-open intervals with offsets. Use this CSV header and replace the fictional sample. Demand and critical load must both be means in kW or both use the corresponding `_kwh` columns for interval energy. Irradiances are interval means. Grid state is 1 when available and 0 during an outage. Align demand and weather before import, or use the local alignment command below. File import resets the permission fields. For pasted edits, verify the source and permissions manually. Local hashes identify the decoded CSV text and canonical records. They do not establish ownership.

```csv
start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c,demand_kw,critical_kw,grid
2024-02-29T11:00+02:00,2024-02-29T12:00+02:00,900,800,180,25,2,1,1
```

- Use up to 40,000 rows, 100 strings, 500,000 row-string pairs and 8 million CSV characters within the 10 MB request limit. An optional CSV column quality accepts measured, estimated, synthetic or unknown; the value applies to the whole interval and is a source declaration. Missing or other flag values are refused. Quality hours and flags are preserved in results and exports; untagged legacy CSVs are still accepted. No silent resampling or imputation. The reporting timezone determines calendar boundaries. An incomplete local calendar never gets annual yield.
- SPA at interval midpoint, isotropic sky and ground, supplied beam and spectral fractions, soiling, Ross steady target, PVWatts DC. See [CC-5 sources](../../docs/sources/entries/pv-cc5-contracts.yaml) and the pinned pvlib implementation. A first-order thermal option integrates a constant target per interval. The difference from equilibrium decays by exp(-duration/time constant). Use the exact interval mean for DC and carry the end temperature forward.
- Each rectangle represents a whole series string. The first design supports one module type and one physical inverter. Geometry uses metres east and south from the upper left. Azimuth is clockwise from north. Check supplied cold open-circuit and hot/cold tracking voltages and aggregate maximum current by MPPT. Enter the cell temperatures these voltages belong to: colder air in the data stops the study. Operating current is DC watts divided by the supplied series operating voltage. Resistive loss is current squared times the two-conductor resistance including rise. Constant conversion efficiency applies once to net DC before one shared AC ceiling.
- Every result carries notices: what it leaves out, and what nobody could check. The page, the reports and the JSON file show them. Read them before the numbers.
- Intervals are at most one hour, because the sun is taken at the middle. Light that the sun cannot give stops the study; the usual cause is a wrong time zone. Rows declared `synthetic` may break this rule and get a notice.
- Potential AC precedes grid outages. Without explicit battery backup, a grid outage disconnects generation and auxiliary load. In that case all mine demand becomes unmet. When online, subtract the transformer fraction, then auxiliary and mine loads. Positive remainder feeds export up to the meter limit. For kVA use the supplied power factor. Remaining excess is curtailed at the meter. Grid imports cover deficits. Avoided imports equal served demand less actual imports and may be negative. Never add self-use to served demand.
- Compare only matching site, resource, series and meter bases. Reported AC and specific yield are potential quantities. The operating point is mean net active injection at the delivery meter, positive for export, divided by 1,000 for MW. Reactive power is unknown. The typed preview has UTC interval duration, sign, MW units, run ID and a deterministic preview ID. Terminal and revision are unverified user labels, not network identifiers confirmed by a power solver. Do not combine the net injection with a second copy of the same demand.

## Additional study modes

- Layout supports simple concave site polygons and polygon exclusions. Use east and south coordinates in metres. Row placement uses the first string as template and validates overlap, rectangular and polygon site setback, polygon interior and MPPT limits. The common site setback is measured as the shortest planar distance from a string footprint to the site polygon; exclusions reject overlap but have no additional buffer. Review actual wiring and route lengths. For one design, quantity results are also available from the CLI.
- Optional IV interpolation requires a complete irradiance-temperature grid with currents at a common voltage grid starting at zero and ending at zero current. It searches maximum power analytically on piecewise-linear segments. Outside the supplied irradiance or temperature range the study fails. For light below the lowest curve, choose `below_lowest`: `refuse`, `zero` (a little too low) or `scale_current` (a little too high). One physical string per MPPT is required for this mode. The default remains PVWatts DC.
- Optional balanced three-phase AC feeder loss uses supplied line voltage, power factor, one-way route and per-phase resistance. Transformer idle power is an energised-only consumption in addition to proportional loss. Detailed AC feeder or idle losses with storage are blocked pending combined model validation.
- Optics supports circular horizon profiles, vertical obstruction prisms, sampled substring shadows, ideal bypass and optimiser approximations, shading between regular rows at a fixed tilt, horizontal-axis tracking with stops/backtracking, and infinite-row bifacial irradiance. Row pitch is entered; when it differs from the layout, the result says so. The canvas presents sampled sun positions and horizon. Terrain, finite-edge and detailed cell-circuit qualification remain outside the model.
- Battery studies support AC or DC coupling, PV-only charging, SOC and energy origin, power/reserve limits, self-use, peak, local-hour schedules and backup. A scheduled interval cannot cross a local hour boundary. Initial charge is supplied by the user. In an outage an empty battery forms no island, so the solar inverter stops too. Storage calculations do not establish electrical islanding feasibility.
- Tariffs are supplied per study, including currency, import, local peak hours, export and monthly demand charges. Lifetime projection repeats one complete year with seeded string ageing, replacement and recurring maintenance. It is a screening cash-flow model. Exceedance estimates require joint, equal-weight adjustment samples and a complete year. The source and horizon are user declarations, without a measured accuracy guarantee.
- Standalone AC / regulated DC compares a separate bus without storage, with priority electrical load and an optional pump curve at one supplied head, tank and withdrawal schedule. Do not add standalone energy to the grid ledger. Monthly pre-sizing is explicitly labelled an energy-only estimate.
- Batch studies accept a list of variants and preserve per-job results and failures. Cancellation is cooperative at study checkpoints and between exports. Ctrl-C marks the active and remaining jobs cancelled, retains completed jobs, and writes the manifest before exit. Result files are staged and published as one directory only after successful export. Projects and exports use resource permission flags. No online service, tariff, commercial catalogue or credential is bundled.

### Optional command-line workflows

```sh
# Generate a project copy with up to four strings from the first string template.
uv run --all-packages python -m apps.solar.layout apps/solar/demo.json /tmp/layout.json --count 4 --gap-east-m 1 --gap-south-m 1

# Weather: start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c
# Demand: start,end,demand_kw,critical_kw
# Availability: start,end,grid
# Metadata: Resource fields except csv_text and alignment, as JSON.
uv run --all-packages python -m apps.solar.align weather.csv demand.csv availability.csv metadata.json /tmp/resource.json
# Replace the project's resource object with this resource JSON.
# Each series must have identical coverage, no gaps, and explicit offsets.

uv run --all-packages python -m apps.solar.batch variants.json --out /tmp/batch-results --cancel 1
uv run --all-packages python -m apps.solar.batch sizing.json --sizing
uv run --all-packages python -m apps.solar.interchange pack apps/solar/demo.json /tmp/study.zip
uv run --all-packages python -m apps.solar.interchange unpack /tmp/study.zip /tmp/reopened.json
# Optional immutable input-and-result replay bundle, with exact local replay verification.
uv run --all-packages python -m apps.solar.interchange pack-run apps/solar/demo.json /tmp/run.zip
uv run --all-packages python -m apps.solar.interchange verify-run /tmp/run.zip /tmp/verified-result.json
# Sizing JSON contains monthly_demand_kwh and monthly_specific_kwh_kwp, each 12 positive values
# (demand may be zero).
uv run --all-packages python -m apps.solar.qualification --minutes 60
uv run --all-packages python -m apps.solar.qualification --minutes 15
```

## Release status

The local implementation covers every Phase 4 milestone at screening depth. The shared contracts, shell and power-scenario integration remain separate from this branch while Phase 3 is under review. Detailed model restrictions and remaining evidence are enumerated by WP in [QUALIFICATION.md](QUALIFICATION.md). Do not treat the standalone preview as an accepted production release.

## Reproduce the checks

```sh
uv run --all-packages pytest -q apps/solar/tests
uv run --all-packages python -m pytest -q packages/py/qe_pv tests/integration/pv
uv run ruff check apps/solar
# After the repository web dependencies and Chromium are installed
cd apps/solar
NODE_PATH="$PWD/../web/node_modules" uv run --all-packages node ../web/node_modules/@playwright/test/cli.js test -c playwright.config.ts
```

Use SOLAR_CHROMIUM for an installed alternate Chromium executable. The development run used Node 26 and local Chromium. The original Python PV suite passed 15 tests, the original web suite passed four PV unit tests and one PV browser journey. See [QUALIFICATION.md](QUALIFICATION.md) for the updated local test evidence and benchmark. The hourly synthetic production reference uses independent arithmetic for a horizontal diffuse-only case including a daily outage. A separate leap-year case tests coverage. These are synthetic and regression results only. No measured site validation, commercial-product comparison or live equipment testing was performed.
