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
