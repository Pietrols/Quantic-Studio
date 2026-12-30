# Phase 5 | Industrial automation and process simulation

Proposal for Peter Kabamba, 30 December 2026. Reworked the same day after product-owner review. All 49 proposed work packages are not started. Owner approval and product-owner review are required before promotion into PLAN.md and the worker queue.

**Product outcome:** an electrical or instrumentation engineer can create a controller project, assign virtual I/O, write a control program in Structured Text or a graphical language, simulate a plant, diagnose interlocks and timing, build an operator screen, inject faults, compare runs and export a reproducible commissioning test report. Use a synthetic copper concentrator as the flagship integrated demonstration, preceded by individual equipment and loop commissioning cases. The first release is an offline engineering simulator, not a deployable or safety-rated plant controller.

**First usable delivery:** M5.1, a complete virtual motor starter in ladder and Structured Text. M5.3 delivers a dewatering station with loop control, trends and alarms. M5.5 delivers one flotation bank under level control, and M5.6 the connected concentrator that is the flagship. M5.8 qualifies the overall scope and documents limitations.

## 1. Baseline and research

The adopted [master roadmap](../../PLAN.md), section 6 and decision D17, already assigns Phase 5 to automation, followed by circuits and control in Phase 6. Extend WP-2.6 and the earlier PLC work, rather than creating an unrelated engine. The [automation dossier](../research/automation/plc-products.md) and [research protocol](../research/automation/README.md) from WP-2.28 are the initial evidence base. They cover Siemens TIA Portal/PLCSIM, Rockwell Studio 5000, CODESYS, OpenPLC and Beremiz, not a mandate to reproduce any commercial interface or implementation.

Revision: main `26a4951` (30 December 2026), with PR #89 merged and WP-2.6 accepted. The measured state is in the [baseline](../benchmarks/automation-baseline-2026-12.md), and every open research item has an owner in the [capability register](../research/automation/capability-register.md). Phase 4 moved to PR #94, which rebuilds solar inside the workbench and replaces #90 and #91; it is open and not assumed accepted. The older dossier's product versions and open evidence gaps must be refreshed during M5.0, not treated as current product qualification. This plan is a source inspection and proposal, not a new vendor execution or hardware test.

| Existing asset | Baseline observed | Phase 5 action |
| --- | --- | --- |
| `packages/py/qe_plc/src/qe_plc/` | Lexer, parser, typed execution, fixed cyclic scan, six timer/counter blocks, discrete motor starter and study runner. Four elementary types (BOOL, INT, REAL, TIME). | Preserve the named `quantic-st-0.1` semantics. Introduce versioned expanded capabilities; compare old traces before migration. |
| `contracts/automation/`, `qe_core/plc_contracts.py` | CC-6 model, scan request/result and validation; one task and digital I/O. | Add controller and task, POU, instance, typed I/O, event/trace and plant-model contracts through approved contract changes. |
| `qe_api/plc`, `qe_cli/plc`, `qe_report/plc` | Existing study and report route. | Keep old routes readable; extend explicit v1 dispatch after shared integration acceptance. |
| `apps/web/src/workspaces/plc/index.tsx` | Controller/device graph and Structured Text textarea with generic study interface. | Original PLC editor, project tree, watch/debug panels, graphical views and operator dashboard. |
| `apps/web/src/power/` (merged in PR #89) | Workbench shell with project store, undo/redo, dialogs, data manager, library, study cases, output and result views. Its diagram and store work on power elements only. | Host the automation workspace in this shell. Extract generic parts through named packages; do not copy them. |
| `packages/ts/canvas` | Small shared package: ports, nodes, edges, layout and connection checks. | Grow it into the one canvas for plant, FBD and HMI (5.39). |
| `/api/v1` jobs and `qe_core` `ResultStore` | Background runs with progress, cancellation, input hash and stored results, dispatched to power engines only. | Add explicit automation dispatch (5.03). |
| `examples/plc`, `tests/integration/plc`, `apps/web/e2e/plc` | Authored baseline example and study/error/browser fixtures. | Freeze every supported legacy trace, expand independent benchmarks and add end-to-end commissioning journeys. |

### Research and engineering evidence

- Close AF1-AF12 and AG1-AG9 from WP-2.28 with a capability/evidence register (supported, limited, missing, not applicable, deferred by approval). Recheck version-specific primary manuals for process images, data types, task priority, timing, timers, counters, retained state and restart. Obtain the applicable IEC 61131-3 edition and relevant exchange specification before claiming conformance. No statement in this proposal establishes IEC compliance.
- Add separate evidence for instrumentation scaling, process dynamics, alarms and data quality. Obtain openly usable sources for model equations and independent reference cases, including written authorization for real plant data. Research protocols and licences before proposing any connector.
- Compare original test programs against authorized licensed or independently implemented references, recording exact version, controller profile, settings, task timing and trace alignment. No vendor code, protected screens, client configuration or paid-standard content is copied. GPL tools, if approved, may only be separate processes; audit exact release, dependencies and generated-code rights. No new external runtime is a mandatory Phase 5 dependency.
- Use synthetic mining cases for public CI. Private references remain in QE-References via the existing environment convention. When a source is unavailable mark the claim unqualified and the source-dependent feature blocked or limited; do not manufacture a default or expected value.

## 2. User experience

Quantic Aero continues the original Vista-era visual direction: blue-green glass-inspired title strips, restrained gloss on command bars, dockable panes, crisp industrial diagrams and accessible high-contrast controls. Use original icons, layout and visual language rather than reproducing a vendor IDE. Keep graphs and print output clean. All functions require keyboard access, visible focus, meaningful status text and scalable layouts.

A single Automation workspace provides:

- Project tree: controllers, tasks, program organisation units (POUs), data types, library, devices, I/O, plant, HMI screens, alarms, scenarios and runs.
- Editors: Structured Text (ST), Ladder Diagram (LD), Function Block Diagram (FBD), Sequential Function Chart (SFC), tag table, I/O wiring and plant diagram; no JSON required for supported tasks, and a JSON tab in every dialog for those who want it (PLAN.md section 7.3). Show generated intermediate representation in a read-only/debug view and retain the original source.
- Command bar: Validate, Build, Simulate, Pause, Step, Reset, Run scenario, Compare and Export. Never use a physical Download/Write command in the simulator.
- Debug panel: source-linked diagnostics, scan time and task order, watch values, changes, trace timeline, breakpoints, simulated overrides with a visible active banner and reset.
- Operator view: locally simulated switches, indicators, process values, setpoints, trends, alarms and acknowledgement history. Differentiate simulated override from operator request and controller output.
- Results: immutable run ID and input hash, exact engine and profile, model assumptions, outcomes, unresolved tests and exports. Edits make previous runs stale rather than rewriting them.

**Flagship extension:** [Concentrator and process instrumentation engineering](PHASE-5-CONCENTRATOR.md) defines a shared plant graph, material streams, instrument loops, equipment faceplates, dynamic models and plant-wide SCADA. It is a mandatory proposed delivery outcome, not merely an example library. It is reached in two steps: one flotation bank (M5.5), then the connected plant (M5.6).

## 3. Delivery sequence

| Milestone | WPs, in build order | Exit demonstration |
| --- | --- | --- |
| M5.0 Foundation | 5.00, 5.01, 5.02, 5.03, 5.04 | Freeze legacy behaviour, migrate a copy, validate invalid models and replay a versioned scan from CLI/API. |
| M5.1 PLC programming in ladder and ST | 5.05, 5.06, 5.07, 5.08, 5.09, 5.16, 5.10 | Build the motor starter in LD and ST from an empty project, run timed starts and trip/reset scenarios, see identical scan traces, save and replay from the browser. |
| M5.2 Runtime, instrumentation and loop control | 5.11, 5.12, 5.13, 5.14, 5.15, 5.41 | Two tasks contend deterministically, analog signals carry quality, restart and watchdog outcomes repeat, and a PID called from a periodic task matches hand-computed steps. |
| M5.3 Dewatering station | 5.38, 5.39, 5.19, 5.42, 5.20, 5.27, 5.28, 5.29, 5.21 | Draw a sump with duty/standby pumps, control its level with the M5.2 PID, watch trends and alarms on an operator screen, inject a pump failure and replay it with a closed tank balance. |
| M5.4 FBD, SFC and commissioning | 5.17, 5.18, 5.30 | Run the level loop in FBD and the conveyor sequence in SFC, then export commissioning records with passed, failed and not-run steps. |
| M5.5 Flotation bank | 5.40, 5.45, 5.44 | Open a cell faceplate, change a virtual level setpoint, disturb the feed and trace the response through loop sheet, trend and alarm. |
| M5.6 Connected concentrator | 5.43, 5.48, 5.46, 5.31, 5.47 | Run the whole synthetic plant from feed to tailings with recycles, drill from overview to faceplate, and replay a disturbance with a reconciled material balance. |
| M5.7 Devices, virtual communication and suite links | 5.22, 5.23, 5.24, 5.25, 5.26 | Trace a virtual device through its channel to a program and pass isolated Modbus tests. 5.25 and 5.26 are optional. |
| M5.8 Exchange, scalability and qualification | 5.32, 5.33, 5.34, 5.35, 5.36, 5.37 | Import supported exchange files, show all unsupported portions, replay every milestone offline and publish a capability/qualification matrix. |

**Order rule.** A WP comes after everything it consumes, and each milestone runs end to end: input, control, response, display and saved record. So alarms and trends come before the faceplates that show them, streams before the tanks and pumps that carry them, and one drawing canvas before the three editors that need it. WP IDs are stable names, not a sequence; follow the milestone table and the Needs column.

**Entry condition for M5.0: met.** WP-2.6 was accepted with repairs on 30 December 2026 (PR #95). Adding, deleting and saving input events is left to 5.04 and 5.09.

**Isolated from Phase 4.** Peter decided on 30 December 2026 to build Phase 5 apart from Phase 4 and to integrate when Phase 4 is ready. Phase 4 changes the shared API jobs, the result store, the workbench shell and the web entry pages; Phase 5 leaves those alone until PR #94 is merged. 5.00 to 5.02 and the engine packages 5.05 to 5.07 need none of them. 5.03 and 5.04 are the integration step. Before each Phase 5 merge the branch is merged with the Phase 4 branch in a scratch worktree and the PLC tests run there.

Each package has its own branch and PR, tests, learning note and evidence. Dependency suffixes below refer to WP-5.xx unless named otherwise. Every milestone includes the preceding gate. A group of WPs with disjoint paths may be developed in parallel only after the dependencies are met. Proposed acceptance criteria become binding only after adoption.

## 4. Work packages

### M5.0 | Foundation

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.00 | WP-2.28, WP-2.6 (entry condition below) | Baseline and research refresh. Run legacy contracts, parser, timers/counters, scan images, first plant, event preview, CLI/API/report and browser tests on a frozen revision. Record version and input hashes; distinguish pass/fail/skipped/unsupported. Map AF/AG gaps and source rights. Refresh section 1 against the revision then on main, including the old-workbench retirement in WP-3.59. |
| 5.01 | 00, shared contract approval | Versioned project/controller/resource/task/POU/tag/instance/I/O/diagram contracts, stable IDs and typed units; define capability profiles. Migrate CC-6 on a copy; validate duplicate IDs, missing links, unsupported major versions and unchanged legacy files; regenerate Python/TS bindings. |
| 5.02 | 01 | Native lexer/AST/type checker and versioned intermediate representation (IR) architecture with source spans, stable node IDs and declared execution order. Preserve old parser; test name collisions, typed invalid expressions, unsupported features, deterministic IR and source mapping. |
| 5.03 | 01, shared result/API acceptance | Extend the merged `/api/v1` jobs, runner and `ResultStore` instead of adding a second job system: today the job payload, engine name and result judgement are written for power only. Add explicit domain dispatch, an immutable automation snapshot, bounded trace pages, cancellation, replay and export identity. Reject unknown command and stale revisions; cancel without optimistic success; every existing power v1 test passes unchanged. |
| 5.04 | 02, 03 | Automation workspace in the merged workbench shell, with controller/tag/task editors, typed validation, save/open and undo that restores the model and stale-result state together. Every dialog also has a JSON tab that edits the same object. Generate a minimal program from fields, run the legacy example, select an error at its source and preserve unsaved changes during navigation. Input events can be added, deleted and saved. The old `workspaces/plc` page keeps working until 5.10 replaces it. |

### M5.1 | PLC programming in ladder and ST

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.05 | 02 | Expand ST expressions, typed elementary/derived values, explicit conversions, arrays and structures in the named subset. Test numeric ranges, finite values, indexing, type errors, overflow policy and exact time units. Unsupported syntax fails at build time. |
| 5.06 | 05 | Functions, reusable user function blocks and program instances, calls and variable scopes; IF/CASE and bounded FOR/WHILE/REPEAT. Independently test instance isolation, parameter modes, aliasing, return values, scope and execution budgets; recursive or nonterminating unsupported constructs fail closed. |
| 5.07 | 06 | Versioned instruction library with boolean/edge logic, TON/TOF/TP and CTU/CTD/CTUD plus comparison/math/string/time operations only where specified. Test zero or changed preset, omitted arguments, conditional/repeated calls, simultaneous reset/load/edge, saturation and source-defined corner cases. No unqualified vendor equivalence. |
| 5.08 | 03, 07 | Deterministic single-task runtime and fault model: sample/execute/commit boundaries, event ordering, initial state, checkpoints, runtime diagnostics. Test events at/between boundaries, sequential dependent assignments, replay and abrupt stop. Preserve exact legacy timing for legacy profile. |
| 5.09 | 04, 08 | ST editor with syntax highlighting, completion from registered symbols, diagnostics, breakpoints and logical single scan/statement stepping, watch window and trace timeline. Paused simulation advances no logical time; debug actions cannot alter unselected variables; reset clears simulated overrides. |
| 5.16 | 02, 07, 09 | LD editor and compiler to native IR, contacts/coils, branches, named block instances and order. Rungs use their own row layout, not the free-form canvas. Test authored rung/branch truth tables, duplicate output policy, feedback and invalid connections. Compare supported LD and ST traces without claiming arbitrary lossless conversion. |
| 5.10 | 09, 16 | Motor starter vertical slice from empty project, written once in LD and once in ST: start, stop, seal-in, overload, reset and feedback displayed. Both programs give the same scan trace for the same events. Compare against scripted expected scan sequences, including fault and restart; export commissioning trace from CLI/API/web, save and reopen. |

### M5.2 | Runtime, instrumentation and loop control

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.11 | 08, approved contract change | Resource configuration, task priority and ordered POU execution, periodic and event-triggered tasks, release times and I/O policy. Define deterministic tie-breaking and modeled execution cost; compare two-task scheduling traces, shared state and unsupported preemption. Explicitly separate logical schedules from actual hardware timing. |
| 5.12 | 11 | Simulated execution budget, missed deadlines, watchdog and bounded event queue. Test simultaneous releases, overrun, queue exhaustion, diagnostic ordering, cancellation and recovery; no real-time or safety guarantee. |
| 5.13 | 11 | Warm/cold restart and retained/non-retained state with explicit checkpoint schema and migration. Verify independent instances, corrupt state, changed schema, missing retention, deterministic replay and visible reset mode. |
| 5.14 | 01, 08 | Typed digital and analog channel/device model, user-entered raw and engineering ranges, unit-aware linear scaling, quality, timestamp, bounded filter/deadband models. Verify endpoints, midpoint, inverted/invalid spans, saturation, open circuit and stale quality using declared channel behaviour. Never assume universal fault thresholds. |
| 5.15 | 09, 12, 13, 14 | Instrumentation and task monitor UI: assignments, task timeline, simulated force/unforce, channels, quality and recorded restart. Verify invalid device wiring, conflicting outputs and signal mismatch; overrides require explicit mode and leave a trace. |
| 5.41 | 07, 11, 14 | Versioned continuous control library called from a periodic task: PID/PI with selectable explicit discrete formulation, tracking, saturation, anti-windup, manual/automatic transfer, cascade and ratio as supported. Test hand-computed steps on a small authored integrating process, saturation recovery, disturbance, mode transfer, bad quality and timestep sensitivity. Do not infer safe tuning or operating setpoints. |

### M5.3 | Dewatering station

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.38 | 01, approved process contract | Hierarchical plant/equipment/stream/tag/loop graph with distinct material, utility, electrical and signal ports and separate diagram layout. It is defined before any tank, pump or screen so that all of them share it. Validate ID references, incompatible ports, disconnected units, explicit recycles and migration. Moving a symbol cannot change a simulation hash. |
| 5.39 | 04, 38 | One shared drawing canvas for plant, FBD and HMI. Grow `packages/ts/canvas` by lifting the generic view, pan/zoom, snapping, selection and routing behaviour out of the merged power diagram, which is tied to power elements today; the power diagram keeps its behaviour and tests. Then add drag/drop symbols, routed pipes and signal connections, keyboard alternatives, grouping, overview map, search, reusable equipment templates and multi-sheet navigation. Build, connect, undo, save and reopen a multi-area plant; selecting a tag highlights the same asset across views. |
| 5.19 | 14, 15, approved plant contract | Plant coupling service with explicit virtual input/output timestamps, discrete events and selected continuous integration methods. Define units/ordering, fixed-step or event boundaries and deterministic restart; test zero/one-scan delay, mass balance, discontinuities and step refinement against independent cases. |
| 5.42 | 19, 38 | Material stream engine and process solver: explicit mass/volume, water/solids, species/grade where supported, units, inventories, boundaries, recycles, time advancement and convergence diagnostics. Independently check two-stream mixer, splitter, tank and recycle closure, positivity, missing compositions and mass conservation. |
| 5.20 | 19, 42 | Original simulated industrial components whose inlets and outlets are the streams of 5.42: motor/contactor feedback, variable-speed drive abstraction, pumps with supplied curves, tanks, valves, conveyors, level/pressure/flow sensors. Use sourced equations and declared parameters; test jam, trip, dry-run signal, sensor failure and conservation where applicable. Missing dynamics are explicitly unknown. |
| 5.27 | 14, 39, approved HMI contract | Display designer on the shared canvas (5.39) and tag binding: original indicators, switches, setpoints, numeric displays, trend and process symbols, reusable screens and navigation. Test typed links, keyboard input, read-only vs simulated command tags, invalid ranges, missing/stale tags and resize/zoom. |
| 5.28 | 15, 27 | Simulated operator runtime with trends, historian sampling, event log and explicit quality/timestamps. Test clock consistency, gap visibility, data retention limits, disconnected data and deterministic trace export. No enterprise availability or throughput claim. |
| 5.29 | 28 | Alarm/event state machine with user-configured priority, limits, deadband, delay, acknowledge and return-to-normal states; separate active from acknowledged and disabled. Test alarm chatter, simultaneous events, acknowledgement before/after clear, stale signal and chronological replay. Do not claim alarm-management standards compliance without evidence. |
| 5.21 | 10, 20, 29, 39, 41 | Dewatering station scenario (D5-03): sump inflow, duty/standby pumps, level PID, alarms, trends and scripted faults on one plant drawing. Run the same test sequence with the LD and the ST program. Add the conveyor plant used by 5.18. Distinguish plant assumption from program failure; the tank balance closes at every step. |

### M5.4 | FBD, SFC and commissioning

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.17 | 16, 39 | FBD editor on the shared canvas (5.39) with typed ports, named stateful instances, explicit evaluation order, feedback-delay elements. Check acyclic networks, illegal algebraic loops, typed wiring and same supported IR output against independent fixtures. Rebuild the dewatering level loop in FBD and match its ST trace. |
| 5.18 | 06, 17, 21 | SFC model with steps, transitions, actions and supported branch/join semantics. Establish versioned qualifier coverage; check initialization, convergence, simultaneous transitions, illegal graph and explicit reset. Unsupported constructs stay visible and block execution. Build the conveyor start, stop and blocked-transfer sequence (D5-02) as the acceptance case. |
| 5.30 | 18, 21, 29 | Scenario and commissioning manager: test steps, expected assertions, starting conditions, event scripts, recording, audit trail, comparison and pass/fail/not-run/blocked results. Test repeatability, failed tests, partially completed runs, changed assumptions, simulated role separation and export provenance. |

### M5.5 | Flotation bank

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.40 | 14, 38 | Instrument catalogue and loop engineering: process measurement, transmitter, signal, terminal/I/O, controller and final element, equipment tag, range, scaling, quality and user-approved protection assumptions. Generate index, I/O schedule, loop and connection sheets; reject ambiguous unit, duplicate tag and unbound signal. |
| 5.45 | 29, 39, 40, 41 | Equipment and instrument faceplates, using the trends and alarms of 5.28 and 5.29: parameters, nameplate/source, live PV/SP/output and units, quality, mode, health, trends, alarms and links to loop/program. Separate configuration edits from simulated commands and immutable results. Test valve, transmitter, pump and tank permissions, stale state, invalid edits, source-linked diagnostics and cross-view identity. |
| 5.44 | 20, 41, 45 | Flotation bank level loop (D5-09): cells in series with slurry inventory, level valves, air flow, PI control and faceplates. Use the level balance and valve relation in the concentrator document. Check one cell against a closed steady state, the bank against an independently written integration, timestep refinement and slurry closure under a feed step. Report hydraulic and control outcomes only: no grade or recovery. |

### M5.6 | Connected concentrator

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.43 | 40, 42 | Sourced bounded process models for ore feed, conveyors, crushing/grinding abstraction, sumps, pumps, hydrocyclone classification, water and reagent dosing; each has a declared model fidelity and parameter source. Verify isolated and connected mass balance, limits and timestep sensitivity. Unsupported comminution performance is not reported as calculated. Starting sources: Gupta and Yan (2006), sections 12.7 (hydrocyclone models, p. 386) and 17.3 (material balance, p. 608). Entry condition: each equation used is checked on the printed page and registered in `docs/sources/entries/`; a model without a readable source delivers mass balance only. |
| 5.48 | 43, 44 | Thickener inventory and water return, conditioning with reagent and pH measurement, rougher/scavenger/cleaner routes and recycles. Starting sources: Gupta and Yan (2006), sections 13.3 (continuous thickeners, p. 406), 18.9.4 (thickener control, p. 651) and 16.4 (flotation kinetics, p. 564). Verify mass/species closure, bounds, recycle convergence and disturbances with independent synthetic references. Separation (grade and recovery) is an optional part: it stays unavailable until calibrated, authorised data and a sourced model exist, and its absence does not block the milestone. |
| 5.46 | 43, 45, 48 | Connected concentrator example and scenario library: feed, grinding/classification, conditioning, flotation, concentrate, tailings, water/recycle. Use synthetic inputs and explicit boundaries; simulate feed disturbance, level response, sensor quality loss and actuator constraint. Verify balances, alarm events, selected trends and outcome replay. |
| 5.31 | 30, 46 | End-to-end concentrator overview with hierarchical area/equipment screens, faceplates, alarms and trends. Operator actions go through the simulated program; report observed sequencing, timing, degraded measurements and unresolved checks. Include plant disturbance and data-quality scenarios with plant-wide alarm, faceplate and historian correlation, and a commissioning record from 5.30. No live operating procedure or safety certification implied. |
| 5.47 | 31 | Plant-scale verification and documentation: independent loop/plant trace checks, source register, original P&ID sheets, instrument index, I/O and loop schedules, capability/fidelity matrix, performance envelope and browser demonstration. Mark all unvalidated metallurgical performance and unavailable standards as unresolved. |

### M5.7 | Devices, virtual communication and suite links

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.22 | 20, 40 | One device library that extends the 5.40 instrument catalogue, not a second catalogue: digital/analog modules, drives, simulated devices and mapping. Record source, ratings, units and applicability. Reject missing parameters, duplicate channel assignments and mismatched signal type; importing a new revision never silently updates installed instances. |
| 5.23 | 15, 22 | Virtual controller-to-device transport abstraction with explicit update, timeout, endian/type, quality and disconnect semantics. Test malformed packets, stale data, duplicate events, delayed acknowledgements and reproducible reconnection. Offline stubs suffice; no plant-network access. |
| 5.24 | 23, licence/protocol review | Bounded Modbus TCP/RTU simulation profiles and test harness using in-process or loopback-only endpoints. Validate supported data model, illegal address/quantity, frame errors and configured register mapping against sourced fixtures. No external scanning, production targets or write-through. |
| 5.25 | 23, licence/protocol review | **Optional.** OPC UA virtual namespace, read/status/timestamp simulation and bounded subscriptions using in-process or loopback-only endpoints. Test bad quality, stale subscriptions, disconnect and unsupported service. Build only after dependencies are approved; otherwise maintain explicit unsatisfied capability and simulated adapter, not a parity claim. |
| 5.26 | 21, accepted Phase 3/4 interfaces | **Optional.** Cross-suite preview: map simulated motor/drive state to a declared power terminal and load assumption; optional PV availability signal only from a frozen Phase 4 trace. Use application orchestration, typed IDs, units, revision hashes and time basis. Reject stale/missing mappings; compare selected snapshots. Never infer fault, arc flash, validated motor transient or islanding behaviour from a PLC trace. |

### M5.8 | Exchange, scalability and qualification

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.32 | 18, format/source review | Import/export original ST text and supported PLCopen XML subset with parser safety, migration preview, versioned capabilities and field-loss ledger. Test invalid XML, external entities forbidden, duplicate IDs and unsupported POU without data loss. Nonstandard instructions require explicit mapping. No vendor-native binary compatibility claim. |
| 5.33 | 27, 30 | CSV tag/device schedules, scenario fixtures, trace CSV/JSON, portable project archive and PDF/Markdown test report. Validate hashes, paths, rights, units and equivalent browser/CLI values; import a sanitized copy and prove unchanged source project and run identity. |
| 5.34 | 21, 24, 30 | Bounded performance study and batch simulation: user-selected workloads, resource/time budgets, trace allocation, streaming/export and cancellation. Record reproducible hardware/version baselines; targets are approved after measurement. Test queue limits, failed jobs isolated and repeatable results after reordering. |
| 5.35 | 10, 24, 32, 33, 34, 47 | Independent verification matrix: authored ST/LD/FBD/SFC references, timers and counters, multi-task traces, communication profiles, scaling, plant conservation, alarm states, restart and failure modes. Record licensed comparison runs where available. Distinguish measured coverage, pending sources and unqualified vendor semantics. Confirm by name that the 5.10 and 5.24 acceptance cases still pass. |
| 5.36 | 31, 35, accepted integration baseline | Clean installation and integrated browser/API/CLI tests across power, PV and automation. Accessibility, keyboard/zoom, cancellation, stale results, offline use, archive recovery, security/licence checks and public fixture demos. Record exact tested commit, environments and skipped checks. |
| 5.37 | 36, recorded decision on 25 and 26 | Independent milestone and release audit: requirements-to-test/trace matrix, source and dependency licences, user guide, learning notes, known limits, readme and release decision. Return numbered rework findings; no automatic milestone acceptance or production deployment. State whether 5.25 and 5.26 were delivered, deferred or dropped, with Peter's decision for each. |

## 5. Technical architecture and run semantics

- Keep `qe_plc` native and isolated: existing legacy modules remain readable; add versioned parser/IR/runtime, libraries, scheduling, I/O and scenario namespaces. Proposed optional plant and communications modules must not introduce domain-to-domain dependencies. Orchestration and power/PV mappings belong at application boundaries. Shared schema/CLI/API/report and shell changes are serialized in named packages. No duplicated shell and no GPL library imports.
- A task samples the declared inputs at its specified logical boundary, evaluates the declared ordered program against typed state, publishes outputs at its modeled commit time, and records plant and channel updates under an explicit coupling schedule. Simultaneous events use a versioned tie-break rule. Actual CPU jitter, device bus delays and industrial real-time guarantees are not inferred. Display both logical simulation time and execution performance separately.
- Version every language and runtime profile; supported features can differ by profile. LD/FBD/SFC compile to a common native representation where semantics are defined, not speculative source-to-source parity. Never execute an unknown instruction as a no-op. Keep user source, source spans and graph positions. Presentation-only coordinates do not change engineering run identity.
- Run identity freezes project hash, effective device definitions, POU/IR versions, task schedule, initial/retained values, plant model, input/scenario events, units, time basis and randomness seed where applicable. Record model equations, parameters, sampled and committed values, warnings, coverage and output hashes. Results are immutable; explicit user action creates a new scenario.
- Sandbox authored programs: interpret a typed bounded IR, no arbitrary Python/JavaScript evaluation, host shell, file access or network access. Bound arrays, loops, recursion policy, traces and jobs. Validate archives and XML, use safe paths, bound uploads, constrain loopback protocol tests, exclude credentials and private plant data, and preserve operator audit events. No unsigned executable plugins.
- All output is simulation-only. Real PLC upload/download, online edits, fieldbus device discovery, remote plant access, hardware-in-the-loop, safety PLC/SIL/PL certification, functional safety design and commercial SCADA redundancy are **outside Phase 5**. They need separate owner-approved plans, hardware access, licensed evidence, security architecture and independent verification. Phase 6 owns general circuit, continuous control and block-diagram simulation, with future coupling via versioned boundaries.

## 6. Mining demonstration pack

Use original synthetic datasets, not client settings or a claim about actual Zambian installations. Parameter values and timing are fixture assumptions or sourced; production field assumptions always require authorization and validation.

| Demo | Milestone | What must be observable |
| --- | --- | --- |
| D5-01 Motor control | M5.1 | The same logic in LD and ST with matching traces. Start/stop, seal-in, overload feedback, reset, command vs actual feedback, event time. |
| D5-04 Instrumentation | M5.2 | Raw/engineering-unit scaling, invalid/stale readings, virtual channel map, filtered trace and explicit quality handling. |
| D5-05 Multi-task | M5.2 | Periodic/event releases, priority tie, retained state and simulated deadline/watchdog fault; no claim about controller timing. |
| D5-03 Pump duty/standby | M5.3 | Simulated level trend, instrument quality, requests, pump feedback, changeover scenario, flow/tank balance and alarm history. |
| D5-06 Operator view | M5.3 | Navigable HMI, trends, alarm acknowledgement and time-aligned trace; the commissioning report follows in M5.4. |
| D5-02 Conveyor sequence | M5.4 | Virtual start permissives and sequential control, blocked transfer or jam, diagnostic identifies failing signal, restart scenario replay. |
| D5-09 Flotation bank level | M5.5 | Cells in series, level valves, feed step, setpoint change, valve limit, sensor fault, faceplate, trend, alarm and slurry balance. No grade or recovery. |
| D5-08 Concentrator flagship | M5.6 | Connected feed, classification, flotation, product/tailings, recycle/water and linked loops; show plant overview, area drilldown, component faceplate, simulated disturbance, source-backed balance and unsupported performance flags. |
| D5-07 Cross-suite | M5.7, optional | Frozen motor/load or PV-availability mapping, input revision, units, previewed snapshot and unresolved network suitability. |

## 7. Execution, owned paths and dependency controls

This proposal is intentionally separate from the live PLAN.md. The Phase 4 work in PR #94 stays untouched. After owner approval, Claude/product owner reviews the scope, allocates unused contract IDs, expands each WP into the live parser-compatible plan using the current merged baseline and assigns queue/owned paths. Use the existing AGENTS.md roles. Early research and authored test design can proceed on isolated branches; no implementation is authorized by this planning document alone.

**Adoption path.** CI accepts a branch only when it is named `wp-<id>-<short-name>` and that WP is already on main. Peter therefore authorised WP-5.90 on main on 30 December 2026. It owns the two Phase 5 documents, as WP-3.9 did for plan v3, and this proposal is delivered from its branch in place of PR #92. The check is not relaxed or bypassed.

| Lane | Proposed owned scope once approved | Shared resources |
| --- | --- | --- |
| D Data/API | Automation schemas, validators, generated bindings, automation-specific API/CLI/report routes | Contract changes run alone on affected schema and generated code. Shared registry/dispatch changes coordinated with power and solar. |
| E Runtime | `qe_plc` versioned IR, instructions, scheduler, I/O and plant capability subtrees | Divide modules and matching test subtrees per WP; no parallel edits to common engine. |
| U Workbench | New `apps/web/src/automation/` and dedicated tests: workspace, editors, debug and HMI. The old `apps/web/src/workspaces/plc/` page is removed in 5.10. | `packages/ts/canvas` and the power diagram change together, only in 5.39. Shell/route/theme only through explicit integration WP; reuse Aero tokens. |
| V Verification | Original PLC benchmark/fixture subtrees, automation demos and learning/source notes | No source-protected fixtures in public tree. Distinct learning and log files per WP. |

Dependencies on other phases: formal automation API/shell integration awaits acceptance of the merged Phase 2/3 work; power/PV mapping awaits accepted relevant shared interfaces. Phase 4 does not block all standalone engine work. Work in separate worktrees, commit every completed subsection with WP ID, one PR per WP (stack at most two where repository rules allow), manager review and green CI before merge. Keep common schemas, workspace lockfile, global routing and theme serial. No edits to parallel Phase 4 work.

## 8. Qualification and release gates

For each WP, supply a source-backed acceptance sheet and learning note, versioned inputs, reference expectations independent of the tested engine, tests for good/negative/edge cases and a record of methods, limitations and unrun tests. No test tolerance change to force a pass.

- Working shown (D11): every calculated result, including PID steps, scaling, tank levels and balances, shows its governing equation, substituted values, result and source.
- Textbook check at every milestone: at least one worked example from an owned book. The private library already holds, by catalogue id: `bolton-2015-plc` and `petruzella-2005-plc` (M5.1, M5.4), `astrom-1995-pid-controllers` and `seborg-2017-process-dynamics-control` (M5.2, M5.3), `boyer-2004-scada` and `liptak-2003-instrument-engineers-handbook-vol1` (M5.3, M5.5), `gupta-2006-mineral-processing-design` and `metso-basics-mineral-processing` (M5.5, M5.6). Where no suitable worked example exists, record the check as not run. Examples load through `QE_REFERENCES`; public output shows pass or fail only.
- Recorded demo at every milestone: a Playwright video of the exit demonstration on the tested commit.
- Core: exact discrete/event ordering and state traces against independent hand-authored expectations; numerical accuracy/timestep tolerances agreed before tests from the applicable source/model; explicit units and convergence/capability diagnostics.
- Tooling: parser/type checker invalid inputs, bounded execution and cancellation, immutable replay, migrations, malformed/untrusted exchange inputs, reports and archive recovery.
- UI: real local API browser journeys for create/build/run/debug, graphical equivalence in supported subsets, virtual wiring, scenario faults, HMI alarm/trend/acknowledgement, save/reopen, stale results, errors and export. Keyboard-only, zoom, high contrast and reduced motion; record public demos at agreed desktop sizes.
- Integration: clean locked dependency installs, Python tests, generated-contract checks, Ruff, text/reference/boundary guards, ownership checks, web unit/build/browser tests and combined power/PV/automation regression. Do not mark skipped private reference runs as passes.
- Release: publish source/licence status, coverage, unsupported syntax and protocol behaviours, tested combinations, performance data, known defects and outstanding checks. Independent reviewer must sign each milestone. Any unqualified feature is blocked from a qualified release claim, explicitly labeled as a preview or deferred only with Peter's approval.

## 9. Decisions requested from Peter

Each item carries the product-owner recommendation of 30 December 2026. The decision is Peter's.

1. **Simulator-first scope.** Recommended: adopt. Physical-controller programming and deployment remain a separate future decision.
2. **Order.** Recommended: motor starter (M5.1), instrumentation and PID (M5.2), dewatering with trends and alarms (M5.3), conveyors and commissioning (M5.4), flotation bank (M5.5), connected concentrator (M5.6). First target: industrial training, design and offline commissioning preparation, not safety certification.
3. **Languages.** Recommended: ST, LD, FBD and SFC, with LD delivered together with ST in M5.1. Legacy `quantic-st-0.1` remains readable. Instruction List and proprietary dialects are not in initial scope.
4. **Protocols and suite links.** Recommended: simulated Modbus (5.24) mandatory; OPC UA (5.25) and the power/PV preview (5.26) optional, each with a recorded decision before release.
5. **Contracts and sources.** Approve contract changes and licensed-source acquisitions individually. A mineral-processing textbook is now in the private library (Gupta and Yan, first edition, 2006), so no purchase is needed before 5.43 starts.

No date or staffing estimate is committed before dependency, source and scope review. No work package status is marked Done by this plan.
