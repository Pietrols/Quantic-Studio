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
| API, files, runs, exports (PDF, Markdown, CSV, DXF, SVG) | `qe_api/v1/solar.py`, `qe_report/pv` | HTTP tests with real worker processes; the DXF was opened with a CAD library without a finding |
| Workbench: site, equipment, plan, conditions, operation, studies and results | `apps/web/src/power/solar` | four browser journeys, one from an empty project |
| Link to the network: the plant at one moment as a generator, then a load flow | `POST solar/to-network` | supply equals load less sun plus losses |

A plant of 5 MW with 14,000 modules takes 6 to 13 seconds for a year of hours on the build machine, with 1.1 GB of memory.

## Coverage of the 60 capabilities

The list is [the parity matrix](../research/pv/parity-matrix.md). "Part" says what is missing.

| State | Capabilities (PVC-) |
|---|---|
| Built | 001, 002, 003, 004, 005, 006, 008, 009, 010, 011, 012, 013, 014 (monthly), 015, 016, 017 (no spectrum), 018, 020, 021, 023, 025, 026, 027, 028, 029, 030, 032, 033, 034, 036, 037, 038, 041, 042, 043, 044, 045, 047, 050, 051, 052, 053, 054, 055, 059 |
| Part | 022: dust by month, not by place. 031: limit in kW, not in kVA. 046: PAN and OND in, DXF out, no project of another program. 048: studies side by side, no automatic series |
| Not built | 007 CAD geometry in. 019 heat stored in the module, matters below 15 minutes. 024 modules that age differently. 035 battery that cuts export peaks. 039 pumping. 040 optimisers. 049 comparison with measured data. 056 uneven ground. 057 rights of each data set as a gate. 060 direct-current networks |
| Not ours | 058 concerns the inside of other products |

Pumping, battery limits and the specialist bus exist in PR 91 as separate parts. They were not carried over untested; pumping is the
first to come back, on the new engine.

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

1. Series of studies: tilt, row distance and inverter ratio in steps, with one table and one curve.
2. Pumping for mine water on the new engine, then optimisers and the limit in kVA.
3. Comparison with measured energy of a real plant. Until then no accuracy at a real site is claimed.
4. Uneven ground, heat stored in the module for data below 15 minutes.
5. Audit by ChatGPT as product manager. The points where a second look helps most: the weak-light rule, the string choice, the dispatch
   without a grid, and the assumption that outages follow a weekly plan.

## Rules that stay

- No comparison with a commercial program is published. Private study notes were used only to check constants and the order of losses.
- Yield says nothing about faults, protection, earthing or islanding. Those need their own studies.
- A result names what it leaves out, on the screen and in the report.
