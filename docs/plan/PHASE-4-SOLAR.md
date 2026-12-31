# Phase 4 | Solar plants

Revision of 30 December 2026 by Claude, after Peter handed Phase 4 over ("It's all yours now"). It replaces the 31 packages of the
first draft (PR 90) and the stand-alone app of PR 91. The branch is `build/phase4-solar-workbench`.

**Outcome.** An engineer opens a mine project, draws the site, fills it with modules, checks the strings, runs a year of weather and
reads where the energy goes. The same project then answers what the plant does for the mine during load shedding, what it saves, and
what it does to the network.

**Why it was rebuilt.** The first engine scaled the power of one module by the number of modules. It knew no rows, no strings and no
bypass diodes, and it could not see that two layouts with the same shaded area lose different amounts. It also ran beside the
workbench, on its own server. The new engine starts from the drawing, and solar is one more document of the project.

## What is built

| Part | Where | Checked against |
|---|---|---|
| Layout: polygons, obstacles, four rackings, setbacks, row distance by shade-free hours | `qe_pv/plant/layout.py` | counts and distances by hand; no module leaves an area or touches an obstacle |
| Shadows: exact between rows, rays for obstacles and other planes, sky and ground view | `plant/shade.py` | a second program that throws single rays; Hottel view factors; endless rows of pvlib |
| Strings, inputs, combiner boxes, cable lengths, voltage limits | `plant/wiring.py` | voltages, lengths and counts by hand |
| Module curves, bypass diodes, strings side by side, differences between modules | `plant/electrical.py` | the diode equation solved by bisection in the test; formula of Bucciarelli |
| Inverter: efficiency by load and voltage, limits, derating | `plant/inverter.py` | points of a made-up data sheet by hand |
| Year: one ledger from the light on level ground to the meter | `plant/simulate.py` | a whole plant over twelve days by hand, within 0.15 percent; every line of the ledger closes |
| Weather: EPW, TMY3, PVGIS, NSRDB, table, twelve monthly sums; checked against the sun | `adapters/pvlib/weather.py`, `plant/weather.py` | two real TMY3 files; files with a known shift |
| Equipment: 21,535 modules and 3,264 inverters of the CEC list, PAN and OND files, typed data | `adapters/pvlib/library.py` | open and short circuit of the file must come out of the equation |
| Operation: demand, outages, limits, battery, generator, tariff, years, exceedance | `plant/operation.py` | small cases by hand; no energy appears or vanishes in random years |
| Pump with tank or sump, affinity laws, pipe curve | `plant/pump.py`, `plant/operation.py` | a pump written as formulas; balance of power and water in 5,760 intervals of chance plants |
| Optimisers, stored heat, uneven ageing, power factor and kVA, direct-current output | `plant/simulate.py`, `plant/inverter.py` | each module of a walled field by hand; one-second steps of the heat balance; Bucciarelli; currents by hand |
| Uneven ground from points | `plant/layout.py`, `plant/shade.py` | single rays on a slope, for rows, a wall and trackers |
| Outlines from CAD (DXF as text) | `plant/cad.py` | files written by hand, and files of a CAD library in three versions |
| Comparison with a meter | `plant/measured.py` | two days and a typical year by hand |
| Archive of a run that is calculated again elsewhere | `plant/replay.py`, `qe_api/v1/solar.py` | forged results with fitting hashes, damaged and hostile archives |
| Series: one study again for each tilt, direction, row distance or inverter ratio | `plant/series.py` | a row equals the study run alone |
| API, files, runs, exports (PDF, Markdown, CSV, DXF, SVG) | `qe_api/v1/solar.py`, `qe_report/pv` | HTTP tests with real worker processes; the DXF was opened with a CAD library without a finding |
| Workbench: site, equipment, plan, conditions, operation, studies and results | `apps/web/src/power/solar` | six browser journeys, one from an empty project, one from a CAD file and a hill to the comparison with a meter |
| Link to the network: the plant at one moment as a generator, then a load flow | `POST solar/to-network` | supply equals load less sun plus losses |

A plant of 5 MW with 14,000 modules takes 6 to 13 seconds for a year of hours on the build machine, with 1.1 GB of memory. Where every module has other surroundings it takes longer: 4 MW on a hill with a wall took 96 seconds and 1.7 GB.

## Coverage of the 60 capabilities

The list is [the parity matrix](../research/pv/parity-matrix.md). "Part" says what is missing.

| State | Capabilities (PVC-) |
|---|---|
| Built | 001, 002, 003, 004, 005, 006, 007, 008, 009, 010, 011, 012, 013, 014 (monthly), 015, 016, 017 (no spectrum), 018, 019, 020, 021, 022 (by month and by area), 023, 024, 025, 026, 027, 028, 029, 030, 031, 032, 033, 034, 035, 036, 037, 038, 039, 040, 041, 042, 043, 044, 045, 047, 048, 049, 050, 051, 052, 053, 054, 055, 056, 057, 059, 060 (converter and cables, no load flow of the direct-current network) |
| Part | 046: PAN, OND and DXF in, DXF out. No project file of another program is read. |
| Not built | none |
| Not ours | 058 concerns the inside of other products |

Limits of these parts, on purpose: rows on a hill are built in level pieces of up to 12 m, and the ground itself throws no shadow. An
optimiser is taken as ideal apart from its efficiency; whether a real one can hold the string is a question for its maker. The converter
for a direct-current network ends at the meter. A meter is compared hour by hour only when the weather is that of the same dates.

## What became of the first implementation (PR 91)

Checked on 30 December 2026 against `apps/solar/QUALIFICATION.md` of that branch, before it is closed.

| Function of PR 91 | Now |
|---|---|
| Replay archive: inputs and result, checked by calculating again | rebuilt here, with a button and in the API. Archives of the old format cannot be read, because the old engine is not carried over |
| Archive of inputs alone | part of the same archive; `solar.json` and `solar/` have the layout of a project folder |
| Repeat of the Phase 2 result (CC-5, `legacy.py`) | the Phase 2 engine and its tests are still in `qe_pv`, unchanged |
| Batch of designs, each with its own error | the series, for one changed value; several studies are started one by one |
| Load, weather and outage files with different intervals (`align.py`) | the operation averages a demand file over the weather. Outages are a weekly plan, not a file |
| Typed module curves from a table (`iv.py`) | not carried over: PAN, CEC list or data sheet |
| Storage, tariff, lifetime, pump, layout, shading | rebuilt in `qe_pv/plant` |
| Register of open findings F01 to F24 | stays the record of that branch. Open here as well: measured data of a site (F05, F11, F15, F18, F21), clean installation on other systems (F01), full audit with a screen reader (F08) |

## Decisions taken here, for Peter to change

| No. | Decision | Reason |
|---|---|---|
| 1 | Solar lives in the power project (`solar.json`) | one save, one undo, one report folder, and the load flow is one step away |
| 2 | White and grey look with warm tones, no blue | the rule of the power workbench; the blue-green glass of the first draft would break it |
| 3 | The old Phase 2 screens stay at `classic.html` | old projects still open; nothing was removed |
| 4 | Weather that cannot exist stops a study. Made-up weather only warns | a wrong time zone is the most frequent and most expensive mistake |
| 5 | PVGIS is asked only when the user presses the button, and gets latitude and longitude only | the program otherwise works without internet |
| 6 | Weak light is estimated when the data sheet is silent, and the result says so | the usual rule for the shunt resistance; better than refusing most data sheets |
| 7 | New conditions start with usual values, and the screen says that they must be replaced | an empty form helps nobody, a silent default misleads |

## What comes next

1. A comparison with the meter of a real plant. The tool is built; the data is missing. Until then no accuracy at a real site is claimed.
2. One try of the PVGIS button on a normal computer. The build machine cannot reach that server.
3. Faster shadows for large fields on hills, and a ground that throws a shadow itself.
4. Audit by ChatGPT as product manager. The points where a second look helps most: the weak-light rule, the string choice, the dispatch
   without a grid, and the assumption that outages follow a weekly plan.

## Rules that stay

- No comparison with a commercial program is published. Private study notes were used only to check constants and the order of losses.
- Yield says nothing about faults, protection, earthing or islanding. Those need their own studies.
- A result names what it leaves out, on the screen and in the report.
