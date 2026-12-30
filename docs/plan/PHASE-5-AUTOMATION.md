# Phase 5 | Industrial automation and process simulation

Proposal for Peter Kabamba, 30 December 2026. All 48 proposed work packages are not started. Owner approval and product-owner review are required before promotion into PLAN.md and the worker queue.

**Product outcome:** an electrical or instrumentation engineer can create a controller project, assign virtual I/O, write a control program in Structured Text or a graphical language, simulate a plant, diagnose interlocks and timing, build an operator screen, inject faults, compare runs and export a reproducible commissioning test report. Use a synthetic copper concentrator as the flagship integrated demonstration, preceded by individual equipment and loop commissioning cases. The first release is an offline engineering simulator, not a deployable or safety-rated plant controller.

**First usable delivery:** M5.1, a complete virtual motor-starter commissioning workflow. M5.3 delivers graphical programming and process simulation. M5.P delivers a connected concentrator process and instrumentation engineering workbench. M5.5 delivers an offline plant-wide operator and supervisory workbench. M5.6 qualifies the overall scope and documents limitations.

## 1. Baseline and research

The adopted [master roadmap](../../PLAN.md), section 6 and decision D17, already assigns Phase 5 to automation, followed by circuits and control in Phase 6. Extend WP-2.6 and the earlier PLC work, rather than creating an unrelated engine. The [automation dossier](../research/automation/plc-products.md) and [research protocol](../research/automation/README.md) from WP-2.28 are the initial evidence base. They cover Siemens TIA Portal/PLCSIM, Rockwell Studio 5000, CODESYS, OpenPLC and Beremiz, not a mandate to reproduce any commercial interface or implementation.

Planning revision: main `4b5e01d`; inspected integration PR #89 at the published head `2aa98c8` (same tree as local `2deb738`) and the solar draft PR #91 at `4a01ac5`. These are draft builds; neither is assumed accepted. The older dossier's product versions and open evidence gaps must be refreshed during M5.0, not treated as current product qualification. This plan is a source inspection and proposal, not a new vendor execution or hardware test.

| Existing asset | Baseline observed | Phase 5 action |
| --- | --- | --- |
| `packages/py/qe_plc/src/qe_plc/` | Lexer, parser, typed execution, fixed cyclic scan, six timer/counter blocks, discrete motor starter and study runner. Four elementary types (BOOL, INT, REAL, TIME). | Preserve the named `quantic-st-0.1` semantics. Introduce versioned expanded capabilities; compare old traces before migration. |
| `contracts/automation/`, `qe_core/plc_contracts.py` | CC-6 model, scan request/result and validation; one task and digital I/O. | Add controller and task, POU, instance, typed I/O, event/trace and plant-model contracts through approved contract changes. |
| `qe_api/plc`, `qe_cli/plc`, `qe_report/plc` | Existing study and report route. | Keep old routes readable; extend explicit v1 dispatch after shared integration acceptance. |
| `apps/web/src/workspaces/plc/index.tsx` | Controller/device graph and Structured Text textarea with generic study interface. | Original PLC editor, project tree, watch/debug panels, graphical views and operator dashboard. |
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
- Editors: Structured Text (ST), Ladder Diagram (LD), Function Block Diagram (FBD), Sequential Function Chart (SFC), tag table, I/O wiring and plant diagram; no JSON required for supported tasks. Show generated intermediate representation in a read-only/debug view and retain the original source.
- Command bar: Validate, Build, Simulate, Pause, Step, Reset, Run scenario, Compare and Export. Never use a physical Download/Write command in the simulator.
- Debug panel: source-linked diagnostics, scan time and task order, watch values, changes, trace timeline, breakpoints, simulated overrides with a visible active banner and reset.
- Operator view: locally simulated switches, indicators, process values, setpoints, trends, alarms and acknowledgement history. Differentiate simulated override from operator request and controller output.
- Results: immutable run ID and input hash, exact engine and profile, model assumptions, outcomes, unresolved tests and exports. Edits make previous runs stale rather than rewriting them.

**Flagship extension:** [Concentrator and process instrumentation engineering](PHASE-5-CONCENTRATOR.md) defines a shared plant graph, material streams, instrument loops, equipment faceplates, dynamic models and plant-wide SCADA. It is a mandatory proposed delivery outcome, not merely an example library.

## 3. Delivery sequence

| Milestone | WPs | Exit demonstration |
| --- | --- | --- |
| M5.0 Foundation | 5.00-5.04 | Freeze legacy behaviour, migrate a copy, validate invalid models and replay a versioned scan from CLI/API. |
| M5.1 PLC programming and debug | 5.05-5.10 | Build a motor-starter program, run timed starts and trip/reset scenarios, inspect scan/trace state, save and replay from the browser. |
| M5.2 Runtime and instrumentation | 5.11-5.15 | Two simulated tasks contend deterministically, typed analog/digital signals carry quality, restart/retention and watchdog outcomes are reproducible. |
| M5.3 Graphical programming and process plant | 5.16-5.21 | Implement the same supported logic in ST and LD/FBD, execute an SFC sequence, show a pump/conveyor plant response and diagnose injected failures. |
| M5.P Concentrator and instrumentation | 5.38-5.47 | Build a connected concentrator, inspect equipment and instrument faceplates, alter a simulated controller setpoint and replay a disturbance with reconciled material balance. |
| M5.4 Industrial devices and virtual communications | 5.22-5.26 | Trace a virtual sensor/device through its channel to a program, execute isolated protocol tests and a cross-suite operating-point preview. |
| M5.5 HMI, SCADA and commissioning | 5.27-5.31 | An operator uses a simulated mine dewatering station, sees trends and alarms, observes a fault and exports a commissioning record. |
| M5.6 Interchange and release qualification | 5.32-5.37 | Import supported exchange files, show all unsupported portions, replay every milestone offline and publish a capability/qualification matrix. |

Each package has its own branch and PR, tests, learning note and evidence. Dependency suffixes below refer to WP-5.xx unless named otherwise. Every milestone includes the preceding gate. A group of WPs with disjoint paths may be developed in parallel only after the dependencies are met. Proposed acceptance criteria become binding only after adoption.

## 4. Work packages

### M5.0 | Foundation

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.00 | WP-2.6, WP-2.28 | Baseline and research refresh. Run legacy contracts, parser, timers/counters, scan images, first plant, event preview, CLI/API/report and browser tests on a frozen revision. Record version and input hashes; distinguish pass/fail/skipped/unsupported. Map AF/AG gaps and source rights. |
| 5.01 | 00, shared contract approval | Versioned project/controller/resource/task/POU/tag/instance/I/O/diagram contracts, stable IDs and typed units; define capability profiles. Migrate CC-6 on a copy; validate duplicate IDs, missing links, unsupported major versions and unchanged legacy files; regenerate Python/TS bindings. |
| 5.02 | 01 | Native lexer/AST/type checker and versioned intermediate representation (IR) architecture with source spans, stable node IDs and declared execution order. Preserve old parser; test name collisions, typed invalid expressions, unsupported features, deterministic IR and source mapping. |
| 5.03 | 01, shared result/API acceptance | Immutable automation job snapshot, explicit study command dispatch, bounded trace pages, cancellation, replay and export identity. Reject unknown command and stale revisions; cancel without optimistic success; keep unrelated power/PV assets unchanged. |
| 5.04 | 02, 03 | Original Aero workspace scaffold with controller/tag/task editors, typed validation and save/open/undo. Generate a minimal program from fields, run the legacy example, select an error at its source and preserve unsaved changes during navigation. |

### M5.1 | ST programming and debug

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.05 | 02 | Expand ST expressions, typed elementary/derived values, explicit conversions, arrays and structures in the named subset. Test numeric ranges, finite values, indexing, type errors, overflow policy and exact time units. Unsupported syntax fails at build time. |
| 5.06 | 05 | Functions, reusable user function blocks and program instances, calls and variable scopes; IF/CASE and bounded FOR/WHILE/REPEAT. Independently test instance isolation, parameter modes, aliasing, return values, scope and execution budgets; recursive or nonterminating unsupported constructs fail closed. |
| 5.07 | 06 | Versioned instruction library with boolean/edge logic, TON/TOF/TP and CTU/CTD/CTUD plus comparison/math/string/time operations only where specified. Test zero or changed preset, omitted arguments, conditional/repeated calls, simultaneous reset/load/edge, saturation and source-defined corner cases. No unqualified vendor equivalence. |
| 5.08 | 03, 07 | Deterministic single-task runtime and fault model: sample/execute/commit boundaries, event ordering, initial state, checkpoints, runtime diagnostics. Test events at/between boundaries, sequential dependent assignments, replay and abrupt stop. Preserve exact legacy timing for legacy profile. |
| 5.09 | 04, 08 | ST editor with syntax highlighting, completion from registered symbols, diagnostics, breakpoints and logical single scan/statement stepping, watch window and trace timeline. Paused simulation advances no logical time; debug actions cannot alter unselected variables; reset clears simulated overrides. |
| 5.10 | 09 | Motor starter vertical slice from empty project: start, stop, seal-in, overload, reset and feedback displayed. Compare scripted expected scan sequences, including fault and restart; export commissioning trace from CLI/API/web, save and reopen. |

### M5.2 | Runtime, instrumentation and scheduling

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.11 | 08, approved contract change | Resource configuration, task priority and ordered POU execution, periodic and event-triggered tasks, release times and I/O policy. Define deterministic tie-breaking and modeled execution cost; compare two-task scheduling traces, shared state and unsupported preemption. Explicitly separate logical schedules from actual hardware timing. |
| 5.12 | 11 | Simulated execution budget, missed deadlines, watchdog and bounded event queue. Test simultaneous releases, overrun, queue exhaustion, diagnostic ordering, cancellation and recovery; no real-time or safety guarantee. |
| 5.13 | 11 | Warm/cold restart and retained/non-retained state with explicit checkpoint schema and migration. Verify independent instances, corrupt state, changed schema, missing retention, deterministic replay and visible reset mode. |
| 5.14 | 01, 08 | Typed digital and analog channel/device model, user-entered raw and engineering ranges, unit-aware linear scaling, quality, timestamp, bounded filter/deadband models. Verify endpoints, midpoint, inverted/invalid spans, saturation, open circuit and stale quality using declared channel behaviour. Never assume universal fault thresholds. |
| 5.15 | 12, 13, 14 | Instrumentation and task monitor UI: assignments, task timeline, simulated force/unforce, channels, quality and recorded restart. Verify invalid device wiring, conflicting outputs and signal mismatch; overrides require explicit mode and leave a trace. |

### M5.3 | Graphical languages and virtual plant

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.16 | 02, 07, 09 | LD editor and compiler to native IR, contacts/coils, branches, named block instances and order. Test authored rung/branch truth tables, duplicate output policy, feedback and invalid connections. Compare supported LD and ST traces without claiming arbitrary lossless conversion. |
| 5.17 | 16 | FBD editor with typed ports, named stateful instances, explicit evaluation order, feedback-delay elements. Check acyclic networks, illegal algebraic loops, typed wiring and same supported IR output against independent fixtures. |
| 5.18 | 06, 17 | SFC model with steps, transitions, actions and supported branch/join semantics. Establish versioned qualifier coverage; check initialization, convergence, simultaneous transitions, illegal graph and explicit reset. Unsupported constructs stay visible and block execution. |
| 5.19 | 14, 15, approved plant contract | Plant coupling service with explicit virtual input/output timestamps, discrete events and selected continuous integration methods. Define units/ordering, fixed-step or event boundaries and deterministic restart; test zero/one-scan delay, mass balance, discontinuities and step refinement against independent cases. |
| 5.20 | 19 | Original simulated industrial components: motor/contactor feedback, variable-speed drive abstraction, pumps with supplied curves, tanks, valves, conveyors, level/pressure/flow sensors. Use sourced equations and declared parameters; test jam, trip, dry-run signal, sensor failure and conservation where applicable. Missing dynamics are explicitly unknown. |
| 5.21 | 16, 17, 18, 20 | Scenario simulation and plant editor with scripted faults, virtual process diagrams and synchronized trends. Build synthetic conveyor and duty/standby dewatering scenarios; compare same test sequence across supported language implementations and distinguish plant assumption from program failure. |

### M5.P | Concentrator process instrumentation and plant-wide engineering

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.38 | 01, 19, approved process contract | Hierarchical plant/equipment/stream/tag/loop graph with distinct material, utility, electrical and signal ports and separate diagram layout. Validate ID references, incompatible ports, disconnected units, explicit recycles and migration. Moving a symbol cannot change a simulation hash. |
| 5.39 | 38, 04 | Large zoom/pan plant canvas with original drag/drop symbols, snapping, routed pipes and signal connections, keyboard alternatives, grouping, overview map, search, reusable equipment templates and multi-sheet navigation. Build, connect, undo, save and reopen a multi-area plant; selecting a tag highlights the same asset across views. |
| 5.40 | 38, 14 | Instrument catalogue and loop engineering: process measurement, transmitter, signal, terminal/I/O, controller and final element, equipment tag, range, scaling, quality and user-approved protection assumptions. Generate index, I/O schedule, loop and connection sheets; reject ambiguous unit, duplicate tag and unbound signal. |
| 5.41 | 40, 07, 11 | Versioned continuous control library: PID/PI with selectable explicit discrete formulation, tracking, saturation, anti-windup, manual/automatic transfer, cascade and ratio as supported. Test hand-computed steps, saturation recovery, disturbance, mode transfer, bad quality and timestep sensitivity. Do not infer safe tuning or operating setpoints. |
| 5.42 | 38, 19, 20 | Material stream engine and process solver: explicit mass/volume, water/solids, species/grade where supported, units, inventories, boundaries, recycles, time advancement and convergence diagnostics. Independently check two-stream mixer, splitter, tank and recycle closure, positivity, missing compositions and mass conservation. |
| 5.43 | 42, 40 | Sourced bounded process models for ore feed, conveyors, crushing/grinding abstraction, sumps, pumps, hydrocyclone classification, water and reagent dosing; each has a declared model fidelity and parameter source. Verify isolated and connected mass balance, limits and timestep sensitivity. Unsupported comminution performance is not reported as calculated. |
| 5.44 | 42, 41, 43 | Flotation cell/bank and thickener abstractions: slurry inventory, air and level actuators, reagent/pH measurement and optional commissioned empirical separation models. Represent rougher/scavenger/cleaner routes and recycles. Grade/recovery require sourced calibrated parameters; otherwise report only supported hydraulic/control outcomes. Verify mass/species closure, bounds, recycle convergence and disturbances with independent synthetic references. |
| 5.45 | 39, 40, 41, 44 | Equipment and instrument faceplates: parameters, nameplate/source, live PV/SP/output and units, quality, mode, health, trends, alarms and links to loop/program. Separate configuration edits from simulated commands and immutable results. Test valve, transmitter, pump and flotation cell permissions, stale state, invalid edits, source-linked diagnostics and cross-view identity. |
| 5.46 | 39, 45 | Connected concentrator example and scenario library: feed, grinding/classification, conditioning, flotation, concentrate, tailings, water/recycle. Use synthetic inputs and explicit boundaries; simulate feed disturbance, level response, sensor quality loss and actuator constraint. Verify balances, alarm events, selected trends and outcome replay. |
| 5.47 | 46 | Plant-scale verification and documentation: independent loop/plant trace checks, source register, original P&ID sheets, instrument index, I/O and loop schedules, capability/fidelity matrix, performance envelope and browser demonstration. Mark all unvalidated metallurgical performance and unavailable standards as unresolved. |

### M5.4 | Devices, virtual communication and suite integration

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.22 | 14, 20, 40 | Revisioned device library and instrument schedules: digital/analog modules, sensors, actuators, drives, simulated devices and mapping. Record source, ratings, units and applicability. Reject missing parameters, duplicate channel assignments and mismatched signal type; importing a new revision never silently updates installed instances. |
| 5.23 | 15, 22 | Virtual controller-to-device transport abstraction with explicit update, timeout, endian/type, quality and disconnect semantics. Test malformed packets, stale data, duplicate events, delayed acknowledgements and reproducible reconnection. Offline stubs suffice; no plant-network access. |
| 5.24 | 23, licence/protocol review | Bounded Modbus TCP/RTU simulation profiles and test harness using in-process or loopback-only endpoints. Validate supported data model, illegal address/quantity, frame errors and configured register mapping against sourced fixtures. No external scanning, production targets or write-through. |
| 5.25 | 23, licence/protocol review | OPC UA virtual namespace, read/status/timestamp simulation and bounded subscriptions using in-process or loopback-only endpoints. Test bad quality, stale subscriptions, disconnect and unsupported service. Optional implementation only after dependencies are approved; otherwise maintain explicit unsatisfied capability and simulated adapter, not a parity claim. |
| 5.26 | 21, 47, accepted Phase 3/4 interfaces | Cross-suite preview: map simulated motor/drive state to a declared power terminal and load assumption; optional PV availability signal only from a frozen Phase 4 trace. Use application orchestration, typed IDs, units, revision hashes and time basis. Reject stale/missing mappings; compare selected snapshots. Never infer fault, arc flash, validated motor transient or islanding behaviour from a PLC trace. |

### M5.5 | Operator HMI, SCADA and commissioning

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.27 | 21, 22, 45, approved HMI contract | Display designer and tag binding: original indicators, switches, setpoints, numeric displays, trend and process symbols, reusable screens and navigation. Test typed links, keyboard input, read-only vs simulated command tags, invalid ranges, missing/stale tags and resize/zoom. |
| 5.28 | 27, 23 | Simulated operator runtime with trends, historian sampling, event log and explicit quality/timestamps. Test clock consistency, gap visibility, data retention limits, disconnected data and deterministic trace export. No enterprise availability or throughput claim. |
| 5.29 | 28 | Alarm/event state machine with user-configured priority, limits, deadband, delay, acknowledge and return-to-normal states; separate active from acknowledged and disabled. Test alarm chatter, simultaneous events, acknowledgement before/after clear, stale signal and chronological replay. Do not claim alarm-management standards compliance without evidence. |
| 5.30 | 28, 29 | Scenario and commissioning manager: test steps, expected assertions, starting conditions, event scripts, recording, audit trail, comparison and pass/fail/not-run/blocked results. Test repeatability, failed tests, partially completed runs, changed assumptions, simulated role separation and export provenance. |
| 5.31 | 30, 47 | End-to-end concentrator overview with hierarchical area/equipment screens, faceplates, alarms and trends; retain original mine dewatering dashboard with duty/standby pumps, virtual level transmitter, manual/automatic request, simulated alarm and failure scenario. Operator actions go through the simulated program; report observed sequencing, timing, degraded measurements and unresolved checks. Include plant disturbance and data-quality scenarios with plant-wide alarm, faceplate and historian correlation. No live operating procedure or safety certification implied. |

### M5.6 | Exchange, scalability and qualification

| WP | Needs | Deliverable and acceptance tests |
| --- | --- | --- |
| 5.32 | 18, format/source review | Import/export original ST text and supported PLCopen XML subset with parser safety, migration preview, versioned capabilities and field-loss ledger. Test invalid XML, external entities forbidden, duplicate IDs and unsupported POU without data loss. Nonstandard instructions require explicit mapping. No vendor-native binary compatibility claim. |
| 5.33 | 27, 30 | CSV tag/device schedules, scenario fixtures, trace CSV/JSON, portable project archive and PDF/Markdown test report. Validate hashes, paths, rights, units and equivalent browser/CLI values; import a sanitized copy and prove unchanged source project and run identity. |
| 5.34 | 21, 25, 30 | Bounded performance study and batch simulation: user-selected workloads, resource/time budgets, trace allocation, streaming/export and cancellation. Record reproducible hardware/version baselines; targets are approved after measurement. Test queue limits, failed jobs isolated and repeatable results after reordering. |
| 5.35 | 32, 33, 34, 47 | Independent verification matrix: authored ST/LD/FBD/SFC references, timers and counters, multi-task traces, communication profiles, scaling, plant conservation, alarm states, restart and failure modes. Record licensed comparison runs where available. Distinguish measured coverage, pending sources and unqualified vendor semantics. |
| 5.36 | 31, 35, accepted integration baseline | Clean installation and integrated browser/API/CLI tests across power, PV and automation. Accessibility, keyboard/zoom, cancellation, stale results, offline use, archive recovery, security/licence checks and public fixture demos. Record exact tested commit, environments and skipped checks. |
| 5.37 | 36 | Independent milestone and release audit: requirements-to-test/trace matrix, source and dependency licences, user guide, learning notes, known limits, readme and release decision. Return numbered rework findings; no automatic milestone acceptance or production deployment. |

## 5. Technical architecture and run semantics

- Keep `qe_plc` native and isolated: existing legacy modules remain readable; add versioned parser/IR/runtime, libraries, scheduling, I/O and scenario namespaces. Proposed optional plant and communications modules must not introduce domain-to-domain dependencies. Orchestration and power/PV mappings belong at application boundaries. Shared schema/CLI/API/report and shell changes are serialized in named packages. No duplicated shell and no GPL library imports.
- A task samples the declared inputs at its specified logical boundary, evaluates the declared ordered program against typed state, publishes outputs at its modeled commit time, and records plant and channel updates under an explicit coupling schedule. Simultaneous events use a versioned tie-break rule. Actual CPU jitter, device bus delays and industrial real-time guarantees are not inferred. Display both logical simulation time and execution performance separately.
- Version every language and runtime profile; supported features can differ by profile. LD/FBD/SFC compile to a common native representation where semantics are defined, not speculative source-to-source parity. Never execute an unknown instruction as a no-op. Keep user source, source spans and graph positions. Presentation-only coordinates do not change engineering run identity.
- Run identity freezes project hash, effective device definitions, POU/IR versions, task schedule, initial/retained values, plant model, input/scenario events, units, time basis and randomness seed where applicable. Record model equations, parameters, sampled and committed values, warnings, coverage and output hashes. Results are immutable; explicit user action creates a new scenario.
- Sandbox authored programs: interpret a typed bounded IR, no arbitrary Python/JavaScript evaluation, host shell, file access or network access. Bound arrays, loops, recursion policy, traces and jobs. Validate archives and XML, use safe paths, bound uploads, constrain loopback protocol tests, exclude credentials and private plant data, and preserve operator audit events. No unsigned executable plugins.
- All output is simulation-only. Real PLC upload/download, online edits, fieldbus device discovery, remote plant access, hardware-in-the-loop, safety PLC/SIL/PL certification, functional safety design and commercial SCADA redundancy are **outside Phase 5**. They need separate owner-approved plans, hardware access, licensed evidence, security architecture and independent verification. Phase 6 owns general circuit, continuous control and block-diagram simulation, with future coupling via versioned boundaries.

## 6. Mining demonstration pack

Use original synthetic datasets, not client settings or a claim about actual Zambian installations. Parameter values and timing are fixture assumptions or sourced; production field assumptions always require authorization and validation.

| Demo | What must be observable |
| --- | --- |
| D5-01 Motor control | Start/stop, seal-in, overload feedback, reset, command vs actual feedback, event time. |
| D5-02 Conveyor sequence | Virtual start permissives and sequential control, blocked transfer or jam, diagnostic identifies failing signal, restart scenario replay. |
| D5-03 Pump duty/standby | Simulated level trend, instrument quality, requests, pump feedback, changeover scenario, flow/tank balance and alarm history. |
| D5-04 Instrumentation | Raw/engineering-unit scaling, invalid/stale readings, virtual channel map, filtered trace and explicit quality handling. |
| D5-05 Multi-task | Periodic/event releases, priority tie, retained state and simulated deadline/watchdog fault; no claim about controller timing. |
| D5-06 Operator view | Navigable HMI, trends, alarm acknowledgement and commissioning report with time-aligned trace. |
| D5-08 Concentrator flagship | Connected feed, classification, flotation, product/tailings, recycle/water and linked loops; show plant overview, area drilldown, component faceplate, simulated disturbance, source-backed balance and unsupported performance flags. |
| D5-07 Cross-suite | Frozen motor/load or PV-availability mapping, input revision, units, previewed snapshot and unresolved network suitability. |

## 7. Execution, owned paths and dependency controls

This proposal is intentionally separate from the live PLAN.md. Phase 3 PR #89, Phase 4 planning PR #90 and Phase 4 build PR #91 stay untouched. After owner approval, Claude/product owner reviews the scope, allocates unused contract IDs, expands each WP into the live parser-compatible plan using the current merged baseline and assigns queue/owned paths. Use the existing AGENTS.md roles. Early research and authored test design can proceed on isolated branches; no implementation is authorized by this planning document alone.

| Lane | Proposed owned scope once approved | Shared resources |
| --- | --- | --- |
| D Data/API | Automation schemas, validators, generated bindings, automation-specific API/CLI/report routes | Contract changes run alone on affected schema and generated code. Shared registry/dispatch changes coordinated with power and solar. |
| E Runtime | `qe_plc` versioned IR, instructions, scheduler, I/O and plant capability subtrees | Divide modules and matching test subtrees per WP; no parallel edits to common engine. |
| U Workbench | `apps/web/src/workspaces/plc/` and dedicated automation tests; original workspace, editors, debug and HMI | Shell/route/theme and dependencies only through explicit integration WP; reuse Aero tokens. |
| V Verification | Original PLC benchmark/fixture subtrees, automation demos and learning/source notes | No source-protected fixtures in public tree. Distinct learning and log files per WP. |

Dependencies on other phases: formal automation API/shell integration awaits accepted Phase 2/3 baseline; power/PV mapping awaits accepted relevant shared interfaces. Phase 4 does not block all standalone engine work. Work in separate worktrees, commit every completed subsection with WP ID, one PR per WP (stack at most two where repository rules allow), manager review and green CI before merge. Keep common schemas, workspace lockfile, global routing and theme serial. No edits to parallel Phase 4 work.

## 8. Qualification and release gates

For each WP, supply a source-backed acceptance sheet and learning note, versioned inputs, reference expectations independent of the tested engine, tests for good/negative/edge cases and a record of methods, limitations and unrun tests. No test tolerance change to force a pass.

- Core: exact discrete/event ordering and state traces against independent hand-authored expectations; numerical accuracy/timestep tolerances agreed before tests from the applicable source/model; explicit units and convergence/capability diagnostics.
- Tooling: parser/type checker invalid inputs, bounded execution and cancellation, immutable replay, migrations, malformed/untrusted exchange inputs, reports and archive recovery.
- UI: real local API browser journeys for create/build/run/debug, graphical equivalence in supported subsets, virtual wiring, scenario faults, HMI alarm/trend/acknowledgement, save/reopen, stale results, errors and export. Keyboard-only, zoom, high contrast and reduced motion; record public demos at agreed desktop sizes.
- Integration: clean locked dependency installs, Python tests, generated-contract checks, Ruff, text/reference/boundary guards, ownership checks, web unit/build/browser tests and combined power/PV/automation regression. Do not mark skipped private reference runs as passes.
- Release: publish source/licence status, coverage, unsupported syntax and protocol behaviours, tested combinations, performance data, known defects and outstanding checks. Independent reviewer must sign each milestone. Any unqualified feature is blocked from a qualified release claim, explicitly labeled as a preview or deferred only with Peter's approval.

## 9. Decisions requested from Peter

1. Adopt the proposed simulator-first scope for Phase 5. Physical-controller programming and deployment remain a separate future decision.
2. Confirm priority M5.1 motor starter, M5.3 conveyors/dewatering, then M5.P concentrator plant and instrumentation, followed by plant-wide HMI/SCADA. First target: industrial training, design and offline commissioning preparation, not safety certification.
3. Confirm ST, LD, FBD and SFC as the four planned languages; legacy `quantic-st-0.1` remains readable. Instruction List and proprietary dialects are not in initial scope.
4. Approve any contract changes and licensed-source acquisitions individually. Confirm whether M5.4 protocols and cross-suite mapping should be mandatory at release or delivered with explicit blocked/unqualified status until external evidence is available.

No date or staffing estimate is committed before dependency, source and scope review. No work package status is marked Done by this plan.
