# Phase 4 | Solar PV design and energy studies

Proposal for Peter Kabamba • 29 December 2026 • All work packages pending

**First outcome.** An engineer can open a Copperbelt mine project, import local weather and demand, lay out a fixed-tilt plant, connect strings to inverters, compare two designs at the same meter and export an auditable energy report. The report explains where energy went, which constraints bound production and what still needs a power study. A second engineer can reproduce it offline.

**First delivery decision.** Prioritise a trustworthy fixed-tilt comparison over detailed 3D editing. Deliver the first usable comparison at M4.1, the mine-site decision at M4.3 and the full proposed phase at M4.6. Keep the last specialist milestone separately estimable. Peter can move it to a future release explicitly. No requirement silently drops out of the phase.

## Review and handover

[The adopted roadmap](../../PLAN.md) assigns solar to Phase 4 under D17. This proposal builds on the [27 requirements](../research/pv/requirements.md), [60 capabilities](../research/pv/parity-matrix.md), [engine inventory](../research/pv/engines.md), [Zambian resource review](../research/pv/resource-data.md), [PVsyst research](../research/pv/pvsyst.md) and [peer comparison](../research/pv/other-products.md). These describe evidence and workflows. Implement original models and UI using independently verified methods.

Reviewed main at `4b5e01d` and [PR 89 at 42831a5](https://github.com/Pietrols/Quantic-Studio/tree/42831a5af6eacb78a4038f55da4cf9554024c124). Claude is still developing Phase 3. The review inspected source and tests at this revision. It does not certify a run, a merge or a completed milestone.

| Finding at that revision | Decision for Phase 4 |
| --- | --- |
| The board still lists SPA and hourly evidence as gaps. The branch already contains `packages/py/qe_pv/tests/test_published_and_full_year.py` with the published sun-position case, 8,760 intervals and monthly reconciliation. | Re-run on the accepted revision, preserve the original baseline and record outcomes before changing any model. Do not rebuild the adapter. |
| `qe_core/pv_contracts.py` rejects repeated inverter IDs across arrays. The pvlib adapter computes inverter output per array. | Preserve this CC-5 rule for old files. A shared physical inverter needs input grouping and one capacity limit. Relaxing the validator alone would double count capacity. |
| The adapter integrates UTC intervals and recognises complete UTC years. The site study needs local billing months, tariff periods and outage chronology. | Keep UTC instants, record the selected calendar and interval convention, and split energy at real boundaries. Display coverage for each calendar independently. |
| `apps/web/src/workspaces/pv/index.tsx` draws arrays and inverters through SuiteCanvas. The graph does not define a physical site layout or individual strings. | Reuse the canvas and shell. Separate geographic coordinates, electrical wiring and screen positions. Make every design edit possible without JSON. |
| `qe_api/v1/execute.py` dispatches load flow, contingency or fault work. The integration branch also has cases, run history and a power workbench. | Keep the existing PV study route during migration. Register explicit domain dispatch before v1 PV jobs. Reject unknown commands before any engine runs. |
| Active power work includes sequence networks and IEC 60909. A PV production trace gives no inverter fault response. | Enable a one-way operating-point handoff first. Keep fault, protection, stability and islanding conclusions unavailable without their own studies and source data. |

**Coordination.** Leave Phase 3, its board and shared schema numbers to Claude. Before implementation, refresh the review against the merged revision, confirm shared interfaces, allocate unused contract IDs, then promote approved packages into PLAN.md and the queue. Until then this document authorises no schema edits or builds. Research, authored test designs and UX review can be prepared independently. Unavailable power interfaces block the bridge only. No parallel edits to the shell, generated types, command registry or schema families.

## What the engineer sees

1. **Project explorer** groups Site, Resources, Equipment, Layout, Strings, Delivery, Demand, Storage, Variants and Runs. The selected variant and data quality remain visible. Duplicate a design without overwriting the baseline.
2. **Design** switches between a scaled plan, electrical diagram and editable schedule. Select a module row to highlight its string, MPPT and inverter in every view. Show distances in project units, orientation relative to north and a keyboard-accessible properties grid. Undo a wiring change independently of a view change.
3. **Check design** opens the output pane with blocking issues first. Selecting a finding focuses the asset and field, shows the applicable limit and source, and explains the affected calculation. Missing ratings cannot produce a green pass.
4. **Run** freezes inputs. Show stage progress, cancel, reopen the last valid run, and identify changed inputs. A cancelled or partial run keeps its own badge and coverage. Never relabel an old result as current.
5. **Compare** aligns variants on the same weather, time and meter basis. Link the loss diagram, monthly bars, duration curve and interval table. Clicking a loss reveals its inputs, equation, units and affected intervals. Explicitly flag changed assumptions and incompatible denominators.
6. **Report** exports the chosen variant, comparison and unresolved checks. The same run ID opens in CLI, API and web. Send a selected operating point to Power only after checking its mapping.

Use Quantic Aero's Vista-era blue-green glass title strips, glossy command bars, dockable panes, compact grids and restrained selection highlights. Keep plots and drawings on plain high-contrast surfaces. Pair colours with text or symbols. Check keyboard focus, reduced motion, high contrast, zoom, narrow panes and a white print/PDF theme. Use original artwork.

## Delivery sequence

| Gate | Package range | Demonstration required to exit |
| --- | --- | --- |
| M4.0 Foundation | 4.00 to 4.03 | Open the legacy example, migrate a copy, reproduce the baseline, reject invalid weather and preserve unrelated project files. |
| M4.1 First comparison | 4.04 to 4.08 | From an empty project compare two fixed-tilt variants in the browser, explain clipping, reload and export the same results offline. |
| M4.2 Buildable model | 4.09 to 4.13 | Trace an installed string through a shared inverter to a meter. Detect an intentionally invalid design before simulation. |
| M4.3 Mine energy | 4.14 to 4.17 | Reconcile demand, outages, export constraints and selected power snapshots for the same mine. |
| M4.4 Advanced design | 4.18 to 4.21 | Explain different production from equal shaded areas and verify tracker and rear-side limits. |
| M4.5 Storage and lifetime | 4.22 to 4.26 | Compare no battery and constrained dispatch, lifetime scenarios, uncertainty and costs with explicit evidence limits. |
| M4.6 Specialist studies and release | 4.27 to 4.30 | Run bounded specialist cases and an independent clean-install release audit. |

Each row below names its immediate prerequisites by suffix. Each package gets its own PR, negative tests, learning note and evidence record. A milestone also requires the preceding milestone and the demonstration above. Numbers in the last column refer to PV-R identifiers in the research. Multiple packages can contribute to one requirement.

## Work packages and acceptance

### M4.0 | Establish a trustworthy baseline

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.00 | WP-2.5 review | Freeze the accepted commit, dependencies, fixtures and expected outputs. Run published SPA, hourly year, leap day, gaps, rejected weather, CLI, API, PDF and browser cases offline. Log discrepancies separately from unrun cases. | 022, 024 |
| 4.01 | 00 | Contract change for versioned sites, variants, asset types, instances, resources and references. Round-trip CC-5 on a copy. Reject dangling IDs. Reorder duplicate names, clone and edit one variant, and verify identity and original bytes. Generate both language types. | 001, 023 |
| 4.02 | 01 | Local CSV and existing series import with a column preview. Record supplier, dataset revision, dates, grid versus site, elevation, raw and transformed hashes, units and separate rights to read, cache and redistribute. Denied export blocks packaging and identifies the asset. | 002, 026 |
| 4.03 | 02 | Normalise interval start/end, mean power versus energy, timezone and quality flags. Test equivalent UTC and Africa/Lusaka inputs, leap and partial years, duplicate/missing intervals, nonfinite values and a boundary crossing midnight. Reject ambiguous instant-to-energy conversion. | 003, 016 |

### M4.1 | Deliver a useful vertical slice

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.04 | 03 | Version solar position, plane-of-array components, incidence-angle modifier and spectral choices. Preserve the simple baseline. Check horizontal diffuse, normal incidence, night and a second tilt independently. Mark absent corrections explicitly and prevent double correction. | 004 |
| 4.05 | 04 | Expose Ross or supplied cell temperature, PVWatts DC, inverter conversion, clipping and named losses. Toggle one loss at a time. At every interval close input to output, show its denominator and reject duplicate loss ownership. | 010, 011, 013, 019 |
| 4.06 | 01, 05 | Add explicit PV job dispatch, immutable snapshots, hashes, cancellation and bounded result pages. Test an unknown command, stale weather, cancel and rerun, and two simultaneous variants. Preserve previous results and unrelated power and PLC assets. | 001, 022 |
| 4.07 | 06 | Site wizard, weather picker, array and inverter forms, typed ports and validation links. Build, save, reopen and clone without raw JSON. Change only tilt, verify only that variant becomes stale, then undo and compare. | 001, 004, 022 |
| 4.08 | 07 | Add interval, monthly and covered-period views, loss diagram, specific yield with explicit capacity basis, comparison and CSV/JSON/Markdown/PDF. Verify CLI/API/web values and downloaded files against the same run. Incomplete calendars cannot display annual yield. | 003, 019, 022, 023 |

### M4.2 | Connect physical design to electrical behaviour

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.09 | 08 | Contract change for equipment revisions, footprints, exclusion areas, racks, modules, strings, MPPT inputs, physical inverters, cable routes, transformers and meters. Reject duplicate ownership and unmapped active modules. Distinguish equipment catalogue changes from installed revisions. | 001, 009, 013, 014 |
| 4.10 | 09 | Scaled roof and ground polygons, setbacks supplied by the designer, row fill, manual placement, string assignment and quantity schedule. Reject overlaps and forbidden areas. A drawing move preserves wiring or names exactly which connections need review. | 001, 005, 023 |
| 4.11 | 09 | Datasheet-backed module curves and steady/transient thermal choices. Check independent current-voltage sweeps, thermal steps, timestep refinement and restart. Reject missing mass, insufficient fit data and out-of-range extrapolation. | 009, 010 |
| 4.12 | 10, 11 | Check cold open-circuit voltage, hot tracking range and input current using supplied design conditions and sourced ratings. Group strings per tracker input and apply shared inverter limits once. Test two orientations, each binding limit and an impossible string. | 006, 013 |
| 4.13 | 12 | Trace cable, transformer and auxiliary losses to the meter. Test a vertical run, an independently calculated resistive loss, no-load loss and a missing length. Distinguish calculated length from an entered estimate. | 011, 014, 019 |

### M4.3 | Answer the mine's operating questions

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.14 | 03, 13 | Align load, critical circuits, scheduled downtime and grid availability at a named meter. Shift an outage by one interval and show the corresponding change in unmet demand. Grid-following PV alone supplies no isolated load during grid loss. | 016, 027 |
| 4.15 | 14 | Allocate site use, imports, exports and curtailment. Distinguish active and apparent limits, reactive assumptions and the enforcement point. Test zero export, reverse flow and identical inverter output with different downstream losses. | 014, 015, 019 |
| 4.16 | 15, accepted power interfaces | Contract change for typed operating-point exchange. Preview a mapped case at peak export, peak import and a user-selected interval. Check sign, base, status, reactive mode and provenance. A failed or stale power run stays visible and cannot overwrite yield. | 023, 027 |
| 4.17 | 16 | Mine comparison report with critical-load shortfall, imports avoided, clipped and curtailed energy and links to power findings. Reconcile a manually worked small trace and a chronological year. Unknown network suitability stays unresolved. | 016, 019, 024, 027 |

### M4.4 | Shading, tracking and bifacial design

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.18 | 10, 17 | Horizon profiles, obstructions and a sun-path view. Compare a hand-derived shadow crossing and an unobstructed plane. Detect existing horizon corrections, invalid coordinate transforms and ambiguous imported units. | 005, 023 |
| 4.19 | 12, 18 | Map shaded cells to substrings, bypass devices and strings. Compare equal shadow areas across two wiring layouts against an independent small circuit. Label area-only estimates and reject unsupported detailed topology. | 006, 011 |
| 4.20 | 18 | Tracker axis, rotation stops, backtracking and terrain applicability. Verify symmetric rows, a binding stop and an unequal-elevation case. Expose residual shade or an explicit model limit. | 007 |
| 4.21 | 19, 20 | Separate front and rear irradiance, ground reflection, edge assumptions and mismatch. Verify a zero-rear baseline and height/albedo sensitivity. Keep approximate row models distinct from validated 3D scenes. | 008 |

### M4.5 | Storage, lifetime and costs

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.22 | 15, 21 | Contract change for AC/DC coupling, energy state, conversion paths, reserves, metering and dispatch permissions. Check empty, full, power-limited, restart and prohibited-export cases. No hidden free initial energy or simultaneous prohibited flows. | 017 |
| 4.23 | 22 | Compare self-consumption, peak shaving, schedules and outage reserves under identical inputs. Track energy origin for export restrictions. Require explicit backup capability for island scenarios. Compare sizing assumptions with WP-3.34 and distinguish dispatch from network feasibility. | 017, 018, 027 |
| 4.24 | 13, 23 | Model degradation, dispersion, maintenance and replacements. Replay a fixed seed and compare uniform versus distributed ageing before and after clipping. Keep warranty limits separate from expected performance. | 011, 012 |
| 4.25 | 24 | Separate measurement error, bias, resource variability, dependence and horizon. Verify known quantiles and annual versus lifetime interpretation. Disable unsupported P50/P90 results and preserve an evidence-gap report. | 020, 024 |
| 4.26 | 23, 25 | User-supplied currency, tariff periods, demand charges, export credits and replacement schedules. Rebuild a synthetic bill and discounted cash flows independently. Show energy-only results when price data are absent. | 021 |

### M4.6 | Specialist workflows and qualification

| WP | Needs | Deliverable and acceptance test | PV-R |
| --- | --- | --- | --- |
| 4.27 | 23, 26 | Standalone loads and pumping. Compare a supplied pump curve and tank balance to a hand case. Track unmet electricity and water demand separately. Reject missing head or efficiency data. | 025 |
| 4.28 | 19, 26 | DC-grid and optimiser paths plus preliminary sizing. Verify an independent small DC case, conversion limits and an unsupported topology. A monthly estimate cannot appear as a chronological result. | 025 |
| 4.29 | 27, 28 | Batch studies and interchange. Shuffle jobs, cancel one, corrupt another and recover successful runs. Verify exported identities, units, supported model settings and a ledger of dropped fields. Block restricted data in a portable archive. | 022, 023, 026 |
| 4.30 | 29 | Replay all milestone demonstrations on clean installations. Record source, licence, accessibility, regression, performance, reference and field evidence per capability. Return numbered findings for every missing release criterion. | 024, 026, 027 |

## Integration contracts

- **Study boundary.** Keep old site, request and result schemas readable. Store new versions side by side. A migration preview lists changed fields, defaults requiring confirmation and unsupported values. Use the project revision, variant, effective equipment, resource and transform hashes, method versions, calendar, command and seed in run identity. Screen coordinates stay outside the engineering hash. A physical orientation change invalidates dependent results.
- **Meter balance.** For an AC-coupled interval expressed in kWh at one bus, PV delivered to the bus + grid import + battery discharge must equal served load + auxiliaries + battery charge + grid export + losses inside the boundary. Demand equals served plus unmet demand. Track potential production, clipping and curtailment upstream. Count each loss once. For DC coupling reconcile a separate DC node before the common inverter. Record opening and closing storage energy and conversion losses. Check each interval before totals.
- **Power bridge.** Exchange a frozen UTC interval, averaging basis, terminal ID, network revision, units, sign convention, P and supported Q or control setpoint, availability and meter location. Map gross generation and loads separately or one net injection, never both. Convert units once. Create a derived scenario, show a diff and link both run IDs. An interval average cannot establish a transient peak. Use WP-3.7 and 3.49 for lifecycle, WP-3.10 to 3.13 for load flow and WP-3.50 to 3.56 for shell conventions after acceptance. No direct import between domain engines.
- **Data rights.** Supply an original openly licensed synthetic Copperbelt teaching case. Keep real mine data local. Recheck RDG1 to RDG8 and product evidence gaps before adding any provider. No required online call, bundled credentials, assumed Zambia coverage or default tariff. Record methods, editions, equations and applicable conditions in source entries.

## Execution and release evidence

| Track | Proposed ownership after adoption | First queue |
| --- | --- | --- |
| Contracts and provenance | `contracts/pv/`, PV validators in `qe_core`, generated bindings through the existing generator | 00, then 01. Reserve shared schema changes for one PR at a time. |
| Solar and verification | `packages/py/qe_pv/`, `tests/fixtures/pv/`, `tests/integration/pv/` | 02 then 03. Prepare independent expected cases before implementation. |
| Application | PV handlers in `qe_api`, `qe_cli`, `qe_report` and tests | Freeze the legacy replay in 00. Implement 06 after 05. |
| Desktop workspace | `apps/web/src/workspaces/pv/`, `apps/web/tests/pv/`, `apps/web/e2e/pv/` | Prepare the comparison walkthrough, then 07 and 08. Coordinate shared components with the shell owner. |

At adoption, assign exact file ownership per package and split any shared registry or contract change before coding. Keep one active change per owned surface. Following M4.1, layout and module modelling can proceed independently after 09. The first integration point is 12.

**Evidence required at each gate**

1. Record commit, dependency versions, fixture licence and hash, independent expected quantities, units, tolerances and rationale before comparison. Preserve failed, skipped and unsupported outcomes. A second call to the same backend checks consistency only.
2. Run the PV subset, contract generation checks, boundary checks and full regression suite on the accepted branch. Record actual commands and outputs. Starting commands from the WP-2.5 plan follow.

```sh
uv run pytest packages/py/qe_pv packages/py/qe_report/tests/pv tests/integration/pv -v
pnpm --filter qe-web test -- tests/pv
pnpm --filter qe-web exec playwright test e2e/pv
pnpm --filter qe-web build
```

3. Preserve a browser trace, exported report, stage residuals and hashes for the demonstration. Reopen the saved project and verify no foreign assets changed. Benchmark hourly and sub-hourly runs for memory, time, cancellation and report size on a recorded machine. Agree budgets before judging performance.
4. Maintain separate evidence for analytical correctness, independent implementation comparisons, licensed product comparisons and calibrated hold-out site measurements. Without authorised data, record field validation as pending. Keep site accuracy, finance suitability and electrical compliance claims disabled until each has its own evidence.
5. Close the milestone only after review of every mapped requirement and replay of the demonstration. Publish the limitations, reproducible examples, migration and rollback instructions, and the decision on each open finding. A successful demo alone cannot close Phase 4.
