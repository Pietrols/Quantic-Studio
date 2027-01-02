# Quantic Studio: Master Plan v2 (build phase)

**Owner:** Peter Kabamba, Quantic Engineering Limited
**Plan version:** 3.0 proposed (4 November 2026), pending ChatGPT agreement and Peter's approval
**Repository:** `Pietrols/Quantic-Studio`
**Previous plan:** `docs/plan/PLAN-v1.md` holds Phases 0 to 2 and the research phase (WP-0.0 to WP-2.30) with every status line and change record. It is history; this file is the live plan.

**Version history**

| Version | Date | Change |
| --- | --- | --- |
| 1.0 to 1.x | 2026-10-07 to 2026-10-30 | Phases 0 to 2 and the research phase, archived in `docs/plan/PLAN-v1.md` |
| 2.0 | 2026-10-31 | Peter ends the research phase and opens Phase 3, the power suite build. Learn-then-build method (section 2). Work split into batches A to D: A and C to Claude, B and D to ChatGPT. Groundwork WPs 3.1 to 3.3 first |
| 3.0 | 2026-11-04 | Peter's new roles: Claude product owner, ChatGPT product manager, DeepSeek workers in OpenCode. Phase 3 restructured into milestones M3.0 to M3.5 with parallel tracks; network model v1 (type/element, terminals, derived bus types); PowerFactory-style workbench as milestone M3.U; textbook worked examples and recorded demos per milestone (sections 7 to 11, decisions D19 to D25) |

This is the single source of truth for what gets built, in what order, by whom, and in what state it is. Every AI model reads it at the start of every session, as `AGENTS.md` requires.

---

## 0. How to use this document

### 0.1 Status legend

Every work package (WP) has exactly one `Status:` line. Only four forms are allowed:

| Status | Exact line format |
| --- | --- |
| Not started | `Status: [ ] Not started` |
| In progress | `Status: [~] In progress \| <model> \| branch <branch-name> \| started <YYYY-MM-DD>` |
| Done | `Status: [x] Done \| implemented by <model> \| commit <short-sha> \| <YYYY-MM-DD>` |
| Changed design | `Status: [!] Changed design \| due to <reason>, while original was <original>, as it was better for <benefit> \| <model> \| <YYYY-MM-DD>` |

Rules:

1. **Done means the implementer has passed all tests and acceptance commands with green CI.** The implementer marks its own WP Done. A different model audits each batch at its end (section 4.1).
2. **Changed design is a record, not a hiding place.** Set it before continuing and copy the same sentence into the WP's `Change record:`. The record stays after the WP is Done.
3. **In progress is optional.** Use it only when a WP pauses across sessions or is blocked.
4. CI validates every status line and checks that a WP branch changes only its owned paths.

### 0.2 Who edits what in this file

| Who | May edit |
| --- | --- |
| Worker (DeepSeek) | Only the `Status:` and `Change record:` lines of its WP |
| Manager (ChatGPT) | Status lines when merging or returning work; findings in new logs |
| Product owner (Claude) | Drafts WPs, acceptance criteria and plan revisions for Peter's approval |
| Peter | Anything. Peter alone approves new WPs, contract changes and edits to sections 0 to 6 |

### 0.3 Reading order for a busy owner

Section 1, then the status lines in sections 7 to 11.

---

## 1. Summary

**What:** one engineering suite that combines what ETAP, PowerFactory and PowerWorld do for power systems, then PVsyst for solar, PLC software for automation, and MATLAB/Simulink and Proteus for circuits and control, so users can switch with little change. CAD (AutoCAD and SolidWorks style) comes later on the SolidCraft and CADCraft forks.

**Where we are (2026-11-04):** no Phase 3 WP has started yet. Phase 0 to 2 delivered contracts, CI, a pandapower adapter (load flow, IEC 60909, motor start), a textbook Newton-Raphson solver, a PLC Structured Text engine and a first web workbench. The research phase (WP-2.10 to WP-2.30) produced the parity matrix, engine inventory, requirements and comparison cases in `docs/research/`. Peter's static survey of the reference engines is in the private reference library.

**Research since plan v2:** the private reference library now holds a 39-chapter ETAP 16 atlas (load flow reproduced to about 0.0002 percentage points on shipped solved cases after a tap-convention repair, one held-out bus still open), a first PowerFactory 15.1 study (object model, load-flow options and inner/outer loop, UI workflow, interchange formats), and studies of Proteus, PVsyst, LogixPro and MATLAB for later phases. Plan v3 uses ETAP for engine behaviour and PowerFactory for data model and workflow.

**Phase 3 goal:** Quantic's own power engines, native Python on NumPy and SciPy, covering every study family in the parity matrix, each showing its working (D11), checked against analytical cases, public benchmarks and reference-product behaviour. pandapower stays as an independent cross-check, not the product engine.

**Release:** one product, close to finished at release. No separate student edition.

---

## 2. Method: learn, then build

Decided by Peter, 2026-10-31.

1. **Learn from everything available.** Agents read the private reference library: textbooks and standards, and the ETAP static survey (`etap-survey/` in `Pietrols/QE-References`: journal, engine reports, pseudocode and the independent prototype). The goal is to understand how each engine is put together: data flow, equations, numerical method, controls, stopping rules, outputs.
2. **We do not copy.** Quantic code is written fresh in Python. No pseudocode, decompiled text or prototype code is pasted or transliterated into this repository.
3. **We do not reinvent the wheel.** Established principles, methods and constants are used as they are. Where the survey shows a tuned value (for example a Gauss-Seidel acceleration factor of 1.47, or fast-decoupled update caps of 0.4 rad and 0.3 pu) that value is the default. It changes only when a benchmark gives a reason.
4. **Reference behaviour is a benchmark.** Survey observations and, later, back-test runs on licensed copies (sister companies, via the products' official scripting interfaces) are test targets alongside published benchmarks.
5. **Private stays private.** This public repository cites the survey only as "private study notes" with an engine family name. Paths, addresses and excerpts from the survey stay in QE-References. The WP-to-survey map is `etap-survey/WP-MAP.md` in QE-References.
6. **Engineering numbers still need a source** (AGENTS.md rule 5): a textbook, standard, published benchmark or the private study notes. Record which in the code comment and in `docs/sources/entries/`.
7. **Every result shows its working** (D11): governing equation, substituted values, result, source.

---

## 3. Architecture

### 3.1 Repository layout (Phase 3 additions in bold)

```
PLAN.md, AGENTS.md, CLAUDE.md, README.md
contracts/                JSON Schemas (common, project, power, pv, automation, studies)
packages/py/
  qe_core/                contracts, units, validation, project IO
  qe_power/
    adapters/pandapower/  independent cross-check (load flow, IEC 60909, motor start)
    textbook/             teaching Newton-Raphson (kept as a second reference)
    native/               Quantic's own power engines (Phase 3)
      core/               network compile, per-unit, sparse Ybus, stamps, factorization
      loadflow/           NR, GS, FD, DC, controls         (M3.1)
      topology/           switching, islands               (M3.1)
      contingency/        N-1, N-2, screening              (M3.1)
      fault/              sequence networks, IEC, ANSI     (M3.2)
      motor/              dynamic motor starting           (M3.3)
      harmonic/           frequency scan, harmonic flow    (M3.3)
      protection/         curves, coordination, arc flash  (M3.3)
      unbalanced/         three-phase phase-domain flow    (M3.4)
      dynamics/           transient stability              (M3.4)
      opf/, stability/, planning/                          (M3.4)
    io/                   MATPOWER, PSS/E, DGS import      (M3.5)
  qe_pv/, qe_plc/, qe_report/, qe_cli/, qe_api/
packages/ts/, apps/web/   workbench (apps/web/src/power/)  (M3.U)
tests/benchmarks/         shared benchmark cases and harness (WP-3.2)
docs/plan/PLAN-v1.md      archived plan
docs/research/            research phase outputs (parity matrix, engines, requirements)
```

### 3.2 Dependency rules (enforced in CI)

1. `qe_core` depends on nothing internal.
2. Domain packages depend only on `qe_core` and `contracts/`. Domain packages never import each other.
3. Only `qe_power/adapters/<engine>/` may import that engine (pandapower). `native/` uses NumPy and SciPy only and never imports an adapter.
4. Inside `native/`, every family depends on `native/core/`; families may use `native/loadflow/` for prefault or initial states; no other cross-family imports without a WP saying so.
5. `qe_cli`, `qe_api` and `qe_report` may depend on any domain package.
6. TypeScript never imports Python; it uses the API with types generated from `contracts/`.

### 3.3 Data flow of a study

```
project (JSON) -> qe_core validates -> native engine (or adapter) -> result JSON with diagnostics,
provenance and calculation trace -> qe_report -> report (Markdown, PDF)
```

---

## 4. Collaboration protocol

### 4.1 Roles and lanes (plan v3)

| Lane | Holder | Phase 3 work |
| --- | --- | --- |
| P | Peter | Owner: decisions, approvals, research requests on his PC, back-test runs on licensed copies |
| PO | Claude | Product owner: writes and revises the plan and acceptance criteria, accepts each milestone, answers requirement questions |
| PM | ChatGPT (Codex) | Product manager: keeps the board and work queue, reviews and merges every worker PR, returns rework, audits each milestone |
| W | DeepSeek agents in OpenCode | Workers: build every WP in tracks E, U, D and V (section 7.1) |

- Workers take WPs from the queue in `docs/agents/BOARD.md` in dependency order and never wait for review: open the PR, move to the next WP, come back for rework.
- **Review:** every PR gets an automatic Codex review (P0 and P1 findings) and a manager review before merge. The milestone audit replaces nothing; it is an extra check on the whole milestone.
- **Credits:** Claude and Peter keep their credits for Lender; Claude acts only at milestone acceptance and plan refreshes. Workers use the OpenCode Go allowance as set out in `AGENTS.md`.
- The full workflow, including how PRs, reviews and rework move without Peter, is `AGENTS.md`.

### 4.2 Work package lifecycle

1. Session review (AGENTS.md section 2), then the next WP in the queue whose dependencies are merged (or open, within the stacking rule of AGENTS.md).
2. Branch `wp-<id>-<short-name>`; change only owned paths, your Status and Change record, your learning note, and new files in `docs/log/` and `docs/sources/entries/`.
3. Tests first or alongside. Numerical code is tested against a reference with recorded provenance.
4. Commit at each completed section of the WP; final commit marks the WP Done with one `completed` log. PR titled `[WP-<id>] <title>` with acceptance output. The manager merges only with green CI and a passed review.

### 4.3 Why there are no merge conflicts

| Shared resource | Mechanism |
| --- | --- |
| Source files | Disjoint owned paths per WP; CI enforces |
| PLAN.md | Each model edits only its own WP status lines |
| Logs and sources | One new file per event or source |
| Contracts | Changed only by a Contract Change WP (4.5) |
| Benchmarks | WP-3.2 owns the harness; each later WP adds cases only under `tests/benchmarks/<family>/` |

### 4.4 Change log entries

`docs/log/<YYYY-MM-DD>-<model>-WP-<id>-<event>.md`, events `completed`, `changed-design`, `audit`, `dispute`. Format as in AGENTS.md section 5.

### 4.5 Contract changes

`contracts/` changes only through a Contract Change WP (CC-n) that Peter approves, that runs alone on the affected schema, bumps the schema version and updates dependants in the same PR. Phase 3 CC WPs are listed inside the batch that needs them.

### 4.6 Definition of Done (every WP)

- All acceptance commands pass on a clean checkout; CI is green.
- New code has tests; numerical code has a reference with provenance; tolerances are never loosened to pass.
- Results carry diagnostics, provenance and a calculation trace (D11).
- The learning note exists in `docs/learning/` and explains the concept and equations for Peter.
- No em dashes anywhere.
- Status set to Done with one completed log.

---

## 5. Decisions register

| ID | Decision | Status |
| --- | --- | --- |
| D1 | Product and repository name: Quantic Studio, `Pietrols/Quantic-Studio` | Agreed 2026-10-07 |
| D2 | Personal GitHub account | Agreed 2026-10-07 |
| D3 | Public repository | Agreed 2026-10-07 |
| D4 | License deferred (recommendation Apache-2.0 code, CC BY 4.0 docs) | Deferred 2026-10-07 |
| D5 | Lane holders: A Claude, B ChatGPT | Agreed 2026-10-07, batches 2026-10-31 |
| D6 | Electrical first; IT deferred | Agreed 2026-10-07 |
| D7 | Books, standards and the survey live only in private `Pietrols/QE-References` | Agreed 2026-10-07 and 2026-10-14; survey added 2026-10-31 |
| D8 | Monorepo with strict boundaries | Recorded in ADR-0001 |
| D9 | JSON Schema contracts, generated Python and TypeScript types | Recorded in ADR-0002 |
| D10 | LV c_min 0.95 (Kasikci 1st ed. Table 1.1 p. 8); revisit when IEC 60909-0 is owned | Decided 2026-10-14 |
| D11 | Every study result shows its working | Required 2026-10-14 |
| D12 | Voltage levels: LV up to 1 kV, MV above 1 kV to 33 kV, HV above 33 kV | Decided 2026-10-14 |
| D13 | Node 26 for local work and CI | Decided 2026-10-14 |
| D14 | Native engines in Python on NumPy/SciPy; Rust only later via PyO3 for proven bottlenecks | Decided 2026-10-21 |
| D15 | Learn-then-build method (section 2), including use of established and survey-observed constants as defaults | Decided by Peter 2026-10-31 |
| D16 | One product release, no separate student edition | Decided by Peter 2026-10-31 |
| D17 | Suite order after power: PV (PVsyst), PLC (TIA Portal, CODESYS), circuits and control (MATLAB/Simulink, Proteus); CAD later on SolidCraft and CADCraft | Decided by Peter 2026-10-31 |
| D18 | Paid standards bought only at release (acquisition list WP-2.29); until then a value without an owned source is a recorded gap | Agreed 2026-10-19 |
| D19 | Network model v1: terminals and implicit cubicles, switches as objects, type/element split with explicit overrides, operating scenarios as overlays, no stored bus type (derived from control modes), following PowerFactory | Proposed 2026-11-04 |
| D20 | Diagrams are a separate contract from topology; one element may have many symbols | Proposed 2026-11-04 |
| D21 | Results never write into inputs; results carry an input hash and become stale on edit; copying results into the model is an explicit action | Proposed 2026-11-04 |
| D22 | Users see PowerFactory's mixed sign convention; engines use one internal convention converted at the result boundary | Proposed 2026-11-04 |
| D23 | Discrete controls move at most one step per outer iteration; repeated control states stop the run as a detected cycle | Proposed 2026-11-04 |
| D24 | Workbench follows PowerFactory's layout and workflow with ETAP touches, in white and grey with no blue; every dialog also has a JSON tab | Proposed 2026-11-04 |
| D25 | Textbook worked examples are private fixtures loaded through `QE_REFERENCES`; public CI uses public benchmarks; each milestone ends with recorded Playwright demos | Proposed 2026-11-04 |
| D26 | Roles: Claude product owner, ChatGPT product manager, DeepSeek workers in OpenCode (AGENTS.md) | Decided by Peter 2026-11-04 |

---

## 6. Roadmap

| Phase | Content | Milestone |
| --- | --- | --- |
| 3 Power suite | Milestones M3.0, M3.1 and M3.U (first worker batch), then M3.2 to M3.5 (sections 7 to 11) | One audit per milestone |
| 3 back-test | Same networks on licensed ETAP/PowerFactory via official scripting, compared with Quantic | after M3.2 |
| 4 Solar PV | PVsyst and HelioScope style design and yield, on research WP-2.23 to 2.26 | planned at end of Phase 3 |
| 5 Automation | PLC (TIA Portal, CODESYS style), on qe_plc and WP-2.28 | planned later |
| 6 Circuits and control | MATLAB/Simulink and Proteus style, on WP-2.27; independent engine part in section 17 | five batches, then screens |
| 7 CAD | On the SolidCraft and CADCraft forks | later |

Each later phase follows the same method: Peter supplies material, agents study it, then build.

---

## 7. Phase 3 delivery structure (plan v3.0)

Proposed by Claude (product owner) on 2026-11-04 for agreement with ChatGPT (product manager) and approval by Peter. Workers are DeepSeek agents running in OpenCode. How they work, review and merge is in `AGENTS.md`; this section says what they build.

### 7.1 Tracks and milestones

Work runs in four parallel tracks with disjoint owned paths, so several worker sessions can run at once without conflicts.

| Track | Content | Worker agent |
| --- | --- | --- |
| E | Native engines in `qe_power/native/` | `qs-engine` |
| U | Workbench in `apps/web/` and `packages/ts/` | `qs-ui` |
| D | Contracts, migration, API, import/export | `qs-engine` (contract WPs run alone) |
| V | Benchmarks, worked examples, recorded demos | `qs-verify` |

| Milestone | WPs | Exit condition |
| --- | --- | --- |
| M3.0 Foundation | 3.0, 3.4, 3.5, 3.6, 3.1, 3.2, 3.3, 3.7, 3.49 | Workflow proven; network v1 contract; native core builds Ybus that matches references |
| M3.1 Load flow | 3.10 to 3.15, 3.17, 3.18, 3.19, 3.16 | Every load-flow method solves public and textbook cases with shown working |
| M3.U Workbench | 3.50 to 3.58, 3.59 | A user builds, runs and reads a load flow entirely in the UI, PowerFactory style, recorded on video |
| M3.2 Short circuit | 3.20, 3.21, 3.27, 3.28, 3.29, 3.26 | IEC 60909 and ANSI duties on native engine, textbook-checked |
| M3.3 Plant studies | 3.22 to 3.25, 3.36 | Motor starting, harmonics, protection, arc flash |
| M3.4 Advanced | 3.30 to 3.35 | Unbalanced, transient stability, OPF, voltage stability, planning |
| M3.5 Interchange and reports | 3.41 to 3.45 | Import/export, libraries, reports |

**First batch for the workers: M3.0, M3.1 and M3.U, 30 WPs.** M3.2 onward are specified at scope level here and are expanded by Claude in WP-3.60 after the M3.1 audit, with a research refresh, as Peter's method requires (deep research every 5 to 7 steps).

### 7.2 Product target for the power suite

A PowerFactory or ETAP user should recognise the workflow without training:

1. **Model**: terminals (busbars) connected through cubicles to elements; switches and couplers are real objects; each element references a **type** from a library (PowerFactory type/element split), with explicit instance overrides.
2. **Bus type is derived, never typed in**: slack, PV and PQ come from element control modes (external grid as reference, generator voltage control, load), as PowerFactory does.
3. **Operating data are separate from equipment data**: an operating scenario overlays dispatch, setpoints, tap positions and switch states; a study case selects grids, scenario and study commands.
4. **Diagrams are separate from topology**: one element may appear in several diagrams; deleting a symbol does not delete the element unless asked.
5. **Study commands are objects with documented options** (load flow command with Basic, Advanced and Iteration Control pages).
6. **Results never write into inputs.** Results are stored per study run with an input hash; editing inputs marks results stale. Copying results into the model (for example tap positions) is an explicit "update model" action.
7. **Every result shows its working** (D11), and every run lists warnings and errors that link back to the element.

### 7.3 Look and feel (for track U)

PowerFactory first, with ETAP touches, in Peter's colours: plain white canvas, grey panels and tabs, no blue.

```
+------------------------------------------------------------------------------------------+
| Menu: File  Edit  Calculation  Data  Output  Tools  Window  Help                         |
| Main toolbar: new/open/save | study case selector | scenario selector | run LF, SC ... |
+---------------------+------------------------------------------------+-------------------+
| Project tree        | Single-line diagram (tabs per diagram)          | Drawing tools     |
| (Data Manager):     | white canvas, IEC symbols, result boxes per     | terminal, line,   |
|  Library            | element side, colour by loading/voltage         | transformer, load,|
|  Network model      |                                                 | generator, grid,  |
|   Grids, Diagrams   |                                                 | switch, shunt ... |
|  Operating scenarios|                                                 |                   |
|  Study cases        |                                                 |                   |
+---------------------+------------------------------------------------+-------------------+
| Output window: progress, info / warning / error, each message links to its element        |
+------------------------------------------------------------------------------------------+
| Status bar: active study case | scenario | selection | zoom | unit system | result state  |
+------------------------------------------------------------------------------------------+
```

- Double-click an element: tabbed dialog (Basic Data, Load Flow, Short Circuit, Dynamics later, Description), type field with library picker, and a JSON tab that edits the same object (Peter: customisability, both JSON and a proper interface).
- Data Manager: tree plus a flexible data grid per element class (sort, filter, bulk edit, paste from spreadsheets).
- Result boxes: per element side, configurable variables and decimals; legend for colour bands.
- Panels dock, resize and hide; toolbar contents and result-box templates are user settings.
- Result sign convention shown to users is PowerFactory's "mixed" convention (branches and loads positive out of the bus, generation positive into the network); engines use one internal convention and convert only at the result boundary.

### 7.4 Reference material and fixtures

- **Reading map**: `research/engineering-software/PHASE3-READING-MAP.md` in the private reference library lists, per WP, which atlas chapters, survey reports and textbook pages to read. Read it before each WP. It points to the newest research through `research/engineering-software/CURRENT.md` there.
- **Public benchmarks** (MATPOWER cases, IEEE test feeders, values computed by our own independent code) live in this repository under `tests/benchmarks/` with licence notes.
- **Textbook worked examples** stay private (AGENTS.md rule 6). Their input data and printed answers are stored in the private library under `fixtures/textbook/<book-id>/<example>.json`. Tests in this repository load them through `QE_REFERENCES` (the path to a local clone) and skip, with a visible message, when it is not set. Public CI therefore runs public benchmarks only; the worker runs textbook checks locally and pastes only pass/fail and error figures into PRs, never the book's numbers.
- **Independent expectations**: no expected value in a test may be produced by the code under test. References come from hand calculation, a textbook, a published solution or an independent implementation (pandapower through its adapter boundary), with provenance.
- **Mandatory load-flow checks** for every method: KCL and power balance, Jacobian against finite differences (NR), PV/PQ limit entry and release, transformer orientation (tap on either side), island references, divergence and singular cases reported as failures. Later families get their own list in WP-3.60.
- **Recorded demos**: Playwright video of each milestone demo. Demos on public cases are attached to the milestone's GitHub release; demos on textbook cases are stored in the private library under `demos/`.

### 7.5 Workbench user journeys (acceptance for M3.U)

Agreed with ChatGPT on 2026-11-04 from its workbench specification. Every journey runs as a Playwright test against the real local API, not mocks.

| ID | Journey | Must hold |
| --- | --- | --- |
| UI-01 | Add and edit terminal, line, transformer, source and load through dialogs | No JSON needed for supported fields; units shown; missing data diagnosed on the field |
| UI-02 | Connect, disconnect and move symbols | Only electrical commands change topology; moving a symbol leaves the input hash unchanged |
| UI-03 | Edit in a sorted Data Manager grid, then undo and redo | The intended ids change; undo restores the model and the stale-result state together |
| UI-04 | Switch project or model with unsaved changes | Save, discard or cancel offered; a late response from the previous project never overwrites the current one |
| UI-05 | Create and compare operating scenarios | Base data preserved; which scenario supplied each value is visible |
| UI-06 | Run a study | Running, cancelled, failed, converged and not-converged look different; no silent fallback to another engine |
| UI-07 | Edit while viewing results | Results go stale visibly; exporting a stale result needs an explicit choice of the historical run |
| UI-08 | Select a violation or diagnostic | The matching element is selected in diagram, grid and dialog alike |
| UI-09 | Configure panels, toolbars and result boxes | Preferences never change solver inputs; restore defaults works |
| UI-10 | Save, close and reopen the project on another machine | Model and diagram layout retained; local preferences optional |
| UI-11 | API unavailable, timeout or save conflict | Clear recovery, unsaved edits kept, no false success |
| UI-12 | Compare and export runs | Engine and version, method, input hash, units, assumptions and diagnostics travel with the export |

Screenshots of the populated network, a selected element, a validation error, a result overlay, a failed solve and an expanded grid are captured at 1366x768 and 1920x1080 on the tested commit, and checked at 200 percent browser zoom with keyboard-only navigation.

---

## 8. Milestone M3.0: Foundation

### WP-3.9 Plan v3 adoption

Status: [x] Done | implemented by Claude | commit 7fedda7 | 2026-11-04
Lane: P (Peter approves), drafted by Claude with ChatGPT's review
Depends on: none
Owned paths: `PLAN.md`, `AGENTS.md`, `opencode.json`, `.opencode/**`, `docs/agents/README.md`, `docs/agents/BOARD.md`, `docs/agents/messages/**`

Authorized by Peter on 2026-11-04: replace the plan with plan v3.0 (roles: Claude product owner, ChatGPT product manager, DeepSeek workers in OpenCode; Phase 3 as milestones M3.0 to M3.5), replace `AGENTS.md` with the v3 workflow, add the OpenCode agent definitions, and hand the board to the product manager. Delivered in PR #84 after review by ChatGPT.

Acceptance: every CI check passes on the PR head, including the ownership check; ChatGPT records agreement in the channel; Peter merges.

Learning note: none.
Change record: none

### WP-3.0 Agentic workflow dry run

Status: [ ] Not started
Lane: W-V (DeepSeek worker), with ChatGPT and Peter
Depends on: none
Owned paths: `docs/agents/workflow/dry-run.md`

Prove the delivery loop of `AGENTS.md` section 3 on a trivial change before any engineering WP:

1. The worker creates branch `wp-3.0-workflow-dry-run`, writes `docs/agents/workflow/dry-run.md` (one paragraph describing the run), commits in two commits, opens a PR with the template, and posts `@codex review`.
2. Codex automatic review (or the mention) posts a review. Record whether it ran automatically.
3. ChatGPT, as manager, requests one deliberate change. Record how the worker received it: comment polled by the local session, `/oc` comment handled by the OpenCode GitHub action, or scheduled action.
4. The worker fixes it on the same branch; ChatGPT merges with green CI.
5. On Peter's PC, record `opencode --version`, `opencode models` and `opencode agent list`; confirm every agent in `.opencode/agents/` loads and resolves to the intended DeepSeek model, and correct the model ids in the agent files if the host lists them differently.
6. Record in the document: which triggers worked, latency of each step, and anything that needed Peter.

Acceptance: PR merged by the manager with green CI; `dry-run.md` records the outcome of every step, including steps that failed and the fallback used.

Learning note: none.
Change record: none

### WP-3.4 Contract Change CC-10: network model v1.0

Status: [x] Done | implemented by ChatGPT and Claude | commit 7473bf8 | 2026-12-30
Lane: W-D (DeepSeek worker), runs alone on `contracts/power/`
Depends on: WP-3.0
Owned paths: `contracts/power/**`, `contracts/common/**`, `packages/py/qe_core/src/qe_core/power/**`, `packages/py/qe_core/tests/power/**`, `packages/ts/contracts/**`, `docs/contracts/network-v1.md`

Add a separately versioned network v1 contract alongside the existing v0.2 contract, with an equipment model that PowerFactory and ETAP users recognise. Preserve existing schema files, IDs, generated exports and consumers until explicit migration. Schema version 1.0.0, `$id` `urn:quantic-studio:contracts:1.0.0:power:network`.

1. **Identity**: every object has a stable `id` (string), `name`, optional `description`, `out_of_service` flag. IDs never encode position.
2. **Containers**: `grids[]` (each with nominal frequency 50 or 60 Hz), `areas[]` and `zones[]` optional.
3. **Terminals** (`terminals[]`): `id`, `grid_id`, `nominal_kv`, `phase_technology` (`ABC`, later others), `usage` (`busbar`, `junction`, `internal`), optional voltage limits `v_min_pu`, `v_max_pu`.
4. **Cubicles** are implicit: each element connection is `{ "terminal": <terminal id> }` held on the element, with a fixed side name (`hv`, `lv`, `tv`, `from`, `to`, `bus`). This keeps PowerFactory's terminal to cubicle to element chain without a separate list.
5. **Switches and couplers** (`switches[]`): two terminal connections, `kind` (`circuit_breaker`, `disconnector`, `load_break`, `fuse`, `coupler`), `closed` default state, optional rated current. Closed ideal switches merge terminals in study preparation.
6. **Types** (`types` object with `line`, `cable`, `transformer_2w`, `transformer_3w`, `synchronous_machine`, `asynchronous_machine`, `load`): rated and per-length parameters only. Units in field names (`r_ohm_per_km`, `uk_percent`, `pcu_kw`, `tap_step_percent`, `tap_min`, `tap_max`, `tap_neutral`, `tap_side`, `vector_group`).
7. **Elements** (`lines[]`, `transformers_2w[]`, `transformers_3w[]`, `loads[]`, `synchronous_machines[]`, `asynchronous_machines[]`, `static_generators[]`, `external_grids[]`, `shunts[]`, `series_reactors[]`): connections, `type_id` where applicable, instance data (`length_km`, `parallel`, `tap_position`), and explicit nullable override fields where an instance may differ from its type. Lines may also carry direct per-unit or ohmic data without a type (`model: "type" | "direct"`).
8. **Control modes** on sources and loads: external grid `control: "slack" | "pv" | "pq"`; synchronous machine `control: "voltage" | "pq" | "slack"` with `v_setpoint_pu`, `q_min_mvar`, `q_max_mvar`, optional `controlled_terminal` for remote control; load model `constant_power | constant_current | constant_impedance | zip | exponential` with coefficients. There is no `bus_type` field anywhere.
9. **Transformer tap controller** on the element: `enabled`, `controlled_terminal`, `v_setpoint_pu`, `deadband_pu` (or upper and lower setpoints), `mode: "stepped" | "continuous"`.
10. **Operating scenarios** (`scenarios[]`): each overrides a whitelisted set of operating fields (switch states, dispatch, setpoints, tap positions, out-of-service flags). Base data plus one active scenario gives the study data.
11. **Units and bases**: system base `base_mva` at network level (default 100). Per-unit conversion happens only in study preparation, never in stored data.
12. Generated Python and TypeScript types; validation errors name the object id and field.

Acceptance:

- Schemas validate the four example networks after migration (WP-3.6 supplies them; this WP includes two hand-written v1 examples: a 3-terminal radial feeder and a 2-grid ring with a coupler).
- Negative tests: missing type reference, connection to unknown terminal, duplicate id, scenario overriding a non-whitelisted field. Each gives a diagnostic naming id and field.
- `docs/contracts/network-v1.md` documents every object with a v0.2 to v1 field map.

Learning note: `docs/learning/network-model-type-element.md`, explaining terminals, cubicles, type versus element, derived bus types and why operating data are separate.
Change record: none

### WP-3.5 Contract Change CC-11: diagram, study case and command contracts

Status: [x] Done | implemented by ChatGPT and Claude | commit 5740a7a | 2026-12-30
Lane: W-D (DeepSeek worker), runs alone on the new schemas
Depends on: WP-3.4
Owned paths: `contracts/project/diagram.schema.json`, `contracts/studies/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/studies/**`, `packages/ts/contracts/src/diagram/**`, `packages/ts/contracts/src/studies/**`, `packages/ts/contracts/scripts/**`, `packages/ts/contracts/src/index.ts`, `packages/ts/contracts/src/generated.ts`, `docs/contracts/diagram-and-study-case.md`

1. **Diagram** (`diagram.schema.json`): `diagrams[]`, each a list of symbols `{ element_id, symbol, x, y, rotation, mirror, side_anchors }` and connection polylines. Many symbols may reference one element. This replaces browser-local layout storage.
2. **Study case**: `id`, `name`, active `grid_ids`, active `scenario_id`, list of command ids, study time (optional), result-box template id.
3. **Load flow command**: `method` (`ac_newton_raphson`, `ac_newton_raphson_current`, `ac_gauss_seidel`, `ac_fast_decoupled_xb`, `ac_fast_decoupled_bx`, `dc`), `flat_start` or `from_previous`, `tolerance_mva` (default 0.001, the documented ETAP criterion of 0.001 MW/Mvar), `max_iterations_inner` (default 25), `max_iterations_outer` (default 20), `consider_q_limits`, `automatic_tap_adjustment` (`off`, `stepped`, `continuous`), `automatic_shunt_adjustment`, `load_voltage_dependency`, `distributed_slack` (`none`, `by_generation`, `by_load`), `gs_acceleration` (default 1.47), `fd_angle_cap_rad` (0.4), `fd_voltage_cap_pu` (0.3), `nr_max_voltage_step_pu` (null, meaning none). Every default names its source in the schema description.
4. **Run/result envelope**: `run_id`, project/model revision, `study_case_id`, `command_id`, `input_hash` (SHA-256 of immutable canonical effective inputs), engine name and version, lifecycle (`queued`, `running`, `completed`, `failed`, `cancelled`), separate convergence and limit-assessment states, diagnostics and trace reference. Specify allowed transitions, cancellation acknowledgement versus process termination, stale-response rejection and artifact/restart policy. Failed or cancelled runs cannot expose a valid engineering result.
5. Existing study request contracts remain valid; the new command objects map onto them in WP-3.49.

Generation ownership is serialized after WP-3.4: the current generator writes src/generated.ts and uses scripts/generate.mjs; add explicit new outputs without deleting legacy exports.

Acceptance: schema tests for every command option and default; round trip through generated Python and TypeScript types; a study case referencing a missing scenario gives a named diagnostic.

Learning note: none (covered by WP-3.4 note and WP-3.55 note).
Change record: none

### WP-3.6 Migration from network v0.2 and adapter projection

Status: [x] Done | implemented by ChatGPT and Claude | commit 5740a7a | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.4
Owned paths: `packages/py/qe_core/src/qe_core/migrate/**`, `packages/py/qe_core/tests/migrate/**`, `packages/py/qe_power/src/qe_power/adapters/pandapower/project_v1.py`, `packages/py/qe_power/tests/adapters/test_project_v1.py`, `packages/py/qe_power/src/qe_power/textbook/project_v1.py`, `packages/py/qe_power/tests/textbook/test_project_v1.py`, `examples/**`, `docs/contracts/migration-v0.2-to-v1.md`

1. `qe_core.migrate.network_v02_to_v1(doc) -> (doc_v1, diagnostics)`: buses become terminals; lines and transformers get direct data (`model: "direct"`); `bus_type` becomes the control mode of the connected source; anything that cannot be mapped is reported, not dropped silently.
2. Migrate every network under `examples/`; keep the v0.2 originals under `examples/legacy-v0.2/` for regression.
3. Projection functions so the pandapower adapter and the textbook solver accept v1 networks (study preparation flattens v1 into their existing inputs). Their existing tests keep passing on migrated examples with identical results (1e-9 pu).

Acceptance: every example migrates with zero error diagnostics; adapter and textbook results on migrated examples equal the v0.2 results; a v0.2 network with an unmappable field produces a named warning.

Learning note: none.
Change record: [!] Changed design | due to the first command line tools and the old workbench still reading version 0.2, while original was migrating every example and moving the old files to `examples/legacy-v0.2`, as it was better for keeping them running until WP-3.59; old files open through import and are tested in both forms | Claude | 2026-12-30

### WP-3.1 Native power core: study preparation and sparse admittance

Status: [x] Done | implemented by ChatGPT and Claude | commit 337cbf1 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.4
Owned paths: `packages/py/qe_power/src/qe_power/native/__init__.py`, `packages/py/qe_power/src/qe_power/native/core/**`, `packages/py/qe_power/tests/native/core/**`, `packages/py/qe_power/pyproject.toml`

Shared base for every native engine. NumPy and SciPy only (D14 and the 2026-11-01 engine-language consensus).

```
prepare(network_v1, scenario_id, grid_ids) -> StudySnapshot | diagnostics
  1. apply scenario overlay to a copy of base data
  2. drop out-of-service elements; record them
  3. merge terminals joined by closed switches/couplers (union-find); map terminal -> electrical node
  4. resolve types and instance overrides; convert to per unit on base_mva and each node's nominal kV
  5. derive node type from control modes: one slack per island (external grid or slack machine),
     PV for voltage-controlling sources with a controlled terminal, PQ otherwise
  6. freeze arrays: node index, element -> (node indices, stamp parameters), id maps for results

build_ybus(snapshot) -> scipy.sparse.csr_matrix (complex)
  pi line:        y = 1/(r + jx); stamp [[y + jb/2, -y], [-y, y + jb/2]]
  2W transformer: off-nominal ratio t and phase shift phi on the tap side, a = t * e^(j phi)
                  [[y/|a|^2, -y/conj(a)], [-y/a, y]]   (tap on from side)
  3W transformer: star equivalent from the three pair impedances, internal star node
  shunts:         diagonal admittance
  assemble with COO triplets, sum duplicates, convert to CSR once

factor(matrix) -> Factor   # scipy.sparse.linalg.splu wrapper; reuse for many right-hand sides
                           # only while the matrix values are unchanged (Newton Jacobians need a
                           # fresh numeric factor each iteration); a factor used after its matrix
                           # changed raises a diagnostic
  singular or near-singular matrix -> diagnostic naming the node set, never an exception to the user

trace module: Trace object that records steps as (equation id, symbolic form, substituted values,
  result, units, source); shared by all engines for D11
```

Transformer per-unit conversion: impedance from `uk_percent` and `pcu_kw` on the rated power, referred to the system base, with the off-nominal ratio computed from the rated voltages against the node nominal voltages and the tap position. Specify tap side, sign and impedance base independently for Quantic nameplate inputs. Private study notes include projection-specific stored-result reconstructions: do not apply a vendor-export impedance normalization to nameplate data or claim predictive vendor equivalence. Input adapters must identify their representation; test canonical stamps independently from original analytical inputs.

Acceptance:

- Ybus for MATPOWER case9, case14, case30 and case118 equals an independent build (pandapower internal Ybus, called only in the test through the adapter boundary) to 1e-12.
- Hand-calculated two-terminal line, tapped transformer (tap on each side, positive and negative steps), phase shifter and three-winding transformer cases match to 1e-12.
- Switch merging: a two-busbar station with a coupler produces one node when closed and two when open.
- Invalid topology (connection to unknown terminal, element with all terminals isolated) gives a named diagnostic.
- `prepare` on case118 runs in under one second warm on CI (recorded, not a product promise).

Learning note: `docs/learning/native-network-and-ybus.md`, explaining per unit, stamps, taps, phase shift, star equivalents and why sparse.
Change record: none

### WP-3.2 Benchmark library and comparison harness

Status: [x] Done | implemented by ChatGPT and Claude | commit 0721296 | 2026-12-30
Lane: W-V (DeepSeek worker)
Depends on: WP-3.6
Owned paths: `tests/benchmarks/README.md`, `tests/benchmarks/harness/**`, `tests/benchmarks/cases/**`, `tests/benchmarks/test_harness.py`, `tests/benchmarks/private_fixtures.py`, `docs/benchmarks/**`

1. Public case library, each with source, licence and a stored reference solution: two-bus and three-bus analytical cases (our own derivation, shown in the README), MATPOWER case9, case14, case30, case57 and case118 converted to network v1, IEEE 4-node feeder (balanced).
2. Reference solutions: pandapower Newton-Raphson at tolerance 1e-10 (independent implementation) stored as JSON with version provenance; where MATPOWER publishes solved values, also the published values with their printed precision.
3. Harness: runs every registered solver on every case it supports and records maximum voltage magnitude error (pu), angle error (degrees), branch P and Q error (MW, Mvar), iterations, run time (cold and warm) and status. Exits nonzero if a solver exceeds its declared tolerance.
Performance evidence additionally records raw repetitions/distributions; model compile, assembly, solve and result/trace costs; peak process memory including native allocations and workers; hardware, OS, exact versions and thread settings. Expand to licence-reviewed larger cases after the small correctness baseline; add contingency/time-series throughput when available. Record unknown product budgets and do not turn preliminary adapter timings into native capacity claims.

4. `private_fixtures.py`: loads `fixtures/textbook/**` from `QE_REFERENCES`; skips with an explicit message when absent; never prints fixture values in test output (only pass/fail and error magnitudes).
5. Register what exists today: textbook NR solver and pandapower adapter. Write `docs/benchmarks/baseline-2026-11.md`.

Acceptance: `uv run pytest tests/benchmarks` passes; the harness fails on a deliberately perturbed reference; baseline lists every case and solver with numbers.

Learning note: `docs/learning/benchmarking-power-solvers.md`, explaining reference solutions, tolerances and why several independent checks.
Change record: [!] Changed design | due to the MATPOWER case files not being covered by the licence of the program, while original was networks and reference solutions stored in the repository, as it was better for reading them from pandapower when the test runs | Claude | 2026-12-30

### WP-3.3 Engine family map and Phase 3 learning index

Status: [x] Done | implemented by DeepSeek | commit 39692ba | 2026-12-30
Lane: W-V (DeepSeek worker)
Depends on: none
Owned paths: `docs/research/power/phase3-family-map.md`

One table, one row per engine family: parity rows covered, WP, textbook and standard sources (by book id and section, no excerpts), public benchmarks, whether private study notes exist, open gaps (standards not owned). Survey paths stay in the private reading map.

Acceptance: every Phase 3 WP appears; every power parity row maps to a WP or is marked deferred.

Learning note: none.
Change record: none

### WP-3.7 Result store and invalidation

Status: [x] Done | implemented by ChatGPT and Claude | commit 0988d9e | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.5
Owned paths: `packages/py/qe_core/src/qe_core/results/**`, `packages/py/qe_core/tests/results/**`

1. Canonical serialisation of study data (base plus active scenario plus study case) and SHA-256 input hash.
2. Result store per project: `results/<study_case_id>/<run_id>.json` plus trace file; index of runs.
3. Staleness: a result is `current` when its input hash equals the hash of the present study data, otherwise `stale`. Stale results stay readable, flagged.
4. `update_model_from_result(result, fields)`: explicit, whitelisted copy of solved operating values (tap positions, generator Q) into the active scenario, returning a diff for the user to confirm.

Acceptance: editing any input field flips results to stale; editing a diagram position does not; update-model writes only whitelisted fields and the diff is exact.

Learning note: none.
Change record: none

### WP-3.49 API v1 for projects, network v1, study cases and results

Status: [x] Done | implemented by Claude | commit e7b9351 | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.5, WP-3.6, WP-3.7
Owned paths: `packages/py/qe_api/src/qe_api/v1/**`, `packages/py/qe_api/src/qe_api/app.py`, `packages/py/qe_api/src/qe_api/runner.py`, `packages/py/qe_api/src/qe_api/worker.py`, `packages/py/qe_api/tests/v1/**`, `tests/integration/test_api_v1.py`, `docs/api/v1.md`

REST endpoints under `/api/v1/`: list and open projects; get and save network (with etag); get and save diagrams; CRUD study cases and commands; run a command (returns `run_id`, then progress events over Server-Sent Events, then result); list runs with stale flags; get result and trace; update model from result. Engine selection by command `method`, routing to native engines as they become available and to the pandapower adapter before that. Existing API stays for the old workbench until WP-3.59.

Reuse and extend the existing bounded process Runner; inventory timeout, byte-limit and slot-release behavior first. Register routes in app.py. Own v1/ integration exclusively until merged; WP-3.18 touches its nested registration paths only afterwards. Native/adapter selection must be explicit in capabilities and provenance, never a silent fallback for an unsupported method.

Acceptance: integration tests for every endpoint including etag conflict, cancellation that terminates the worker, worker failure, resource cleanup, immutable concurrent snapshots, late-response rejection and stale-result flagging after a save.

Learning note: none.
Change record: [!] Changed design | due to native engines existing for every load flow method except the current-injection form, while original was routing unbuilt methods to the pandapower adapter, as it was better for one engine per result and a reference that stays independent | Claude | 2026-12-29

---

## 9. Milestone M3.1: Load flow

Worked-example milestone: when M3.1 closes, the workers solve, on our engines and through the UI, Grainger and Stevenson Example 9.5 (four-bus Newton-Raphson, printed page 353, with the Gauss-Seidel iteration of Examples 9.2 and 9.3 from printed page 338), Glover, Overbye and Sarma 6th edition Examples 6.9 to 6.11 (five-bus system, printed pages 346 to 357), and MATPOWER case9 to case118. Fixtures for the textbook cases are prepared in WP-3.19.

### WP-3.10 Native Newton-Raphson load flow

Status: [x] Done | implemented by ChatGPT and Claude | commit bd0168f | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.1, WP-3.2
Owned paths: `packages/py/qe_power/src/qe_power/native/loadflow/__init__.py`, `packages/py/qe_power/src/qe_power/native/loadflow/newton.py`, `packages/py/qe_power/src/qe_power/native/loadflow/mismatch.py`, `packages/py/qe_power/src/qe_power/native/loadflow/flows.py`, `packages/py/qe_power/src/qe_power/native/loadflow/options.py`, `packages/py/qe_power/tests/native/loadflow/test_newton*.py`, `packages/py/qe_power/tests/native/loadflow/test_flows*.py`, `tests/benchmarks/cases/loadflow/**`

```
solve_nr(snapshot, cmd) -> LoadFlowResult
  V = flat start (|V| = setpoint at PV and slack, 1.0 elsewhere; angle 0) or previous solution
  S_spec(V) = generation - load(V)            # ZIP and exponential loads depend on |V|
  for k in 1..max_iterations_inner:
      S_calc = V * conj(Ybus @ V)             # vectorised, sparse
      dP = P_spec - P_calc  (PV and PQ nodes); dQ = Q_spec - Q_calc (PQ nodes)
      record mismatch norm, worst node, in trace
      if max(|dP|, |dQ|) * base_mva <= tolerance_mva: converged
      J = sparse polar Jacobian from dS/dVa and dS/dVm (vectorised, no per-pair Python loop),
          including the dS_spec/dVm term for voltage-dependent loads
      solve J dx = mismatch with a fresh splu factor (values change each iteration)
      optional cap on |dVm| (nr_max_voltage_step_pu)
      update Va, Vm
  if not converged: status not_converged, result holds last iterate flagged invalid, never as a solution
  Q limits (consider_q_limits): after inner convergence, any PV node whose Q leaves [Qmin, Qmax]
      is clamped and becomes PQ (largest violation first); a clamped node returns to PV when its
      voltage crosses back past the setpoint in the recovering direction; re-solve; cap at
      max_iterations_outer; record every switch in the trace
  slack P and Q, PV Q computed from the solution
```

`flows.py`: branch terminal currents and powers from each branch's own stamp (taps and shunts included), losses per branch, loading in percent of rated current or MVA, node voltage in kV and pu, total generation, load and losses, and a power-balance check (residual reported).

Trace (D11): Ybus summary, the first iteration in full (mismatch vector, Jacobian entries for a chosen node, increment, updated state), every later iteration as norms and worst node, final balance.

Acceptance:

- case9, case14, case30, case57, case118: |V| within 1e-8 pu and angle within 1e-6 degrees of the pandapower reference; branch flows within 1e-6 MW/Mvar; published MATPOWER values within their printed precision.
- The two-bus example of the reading map reproduces its first-iteration increment to four significant figures.
- Q-limit case (case14 with tightened limits): the expected generators switch and the solution matches the reference with the same limits.
- An original analytically infeasible case with documented assumptions, or a deliberately exhausted iteration budget, returns the appropriate failure status with the worst node named. A fixed load multiplier is not proof of infeasibility; distinguish iteration exhaustion from physical infeasibility.
- Agrees with the textbook solver on all its supported cases.
- The analytic Jacobian matches a finite-difference Jacobian to 1e-6 relative on case14 at a non-flat state; KCL and power balance close to 1e-9 pu at every node of every converged case.

Learning note: `docs/learning/native-newton-raphson.md`, with mismatch, the four Jacobian blocks, why quadratic convergence, and Q-limit switching.
Change record: Status: [!] Changed design | due to Newton-Raphson failing behind star-delta transformers (clock number 5), while original was a flat start with every angle at 0, as it was better for converging from angles that follow the transformer phase shifts from the reference node, identical to the original without phase shifts | Claude | 2026-12-29

### WP-3.11 Gauss-Seidel and fast-decoupled solvers

Status: [x] Done | implemented by ChatGPT and Claude | commit bd0168f | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/loadflow/gauss_seidel.py`, `packages/py/qe_power/src/qe_power/native/loadflow/fast_decoupled.py`, `packages/py/qe_power/tests/native/loadflow/test_gauss_seidel*.py`, `packages/py/qe_power/tests/native/loadflow/test_fast_decoupled*.py`

1. Gauss-Seidel: sequential complex voltage update per node from the nodal equation, acceleration factor `gs_acceleration` (default 1.47 from the private study notes; the ETAP help gives 1.2 to 1.7, typically 1.45, so test both), PV nodes compute Q from the current state, update, then reset |V| to setpoint. Stop on the actual power residual, not only voltage change. Iteration budget from the command (ETAP documents 2000 for GS).
2. Fast-decoupled, XB and BX variants: constant B' and B'' factored once each (here factor reuse applies), alternating half iterations, caps 0.4 rad and 0.3 pu per update (private study notes).
3. Both reuse `mismatch.py` and `flows.py` from WP-3.10 and produce the same result structure and trace format.

Acceptance: both solve case9 to case118 to the NR solution within 1e-6 pu (they need not match NR's iteration history); GS fails cleanly (not_converged) on a case with a series capacitor where it is known to struggle; iteration counts recorded in the benchmark baseline.

Learning note: `docs/learning/gauss-seidel-and-fast-decoupled.md`.
Change record: none

### WP-3.12 Control outer loop: taps, switched shunts, remote voltage, load models

Status: [x] Done | implemented by Claude | commit d81ae04 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/loadflow/controls/**`, `packages/py/qe_power/tests/native/loadflow/controls/**`, `packages/py/qe_power/src/qe_power/native/loadflow/loads.py`, `packages/py/qe_power/tests/native/loadflow/test_loads*.py`

1. Stepped tap control: after inner convergence, each controlled transformer whose controlled-terminal voltage lies outside its band moves **one step** toward the band per outer iteration (PowerFactory documents one step per outer iteration to avoid hunting); respects tap limits; reports limit reached.
2. Continuous tap control: tap ratio as an extra unknown replacing the controlled voltage equation, then rounded to the nearest step with a final re-solve when the command asks for discrete results.
3. Switched shunts: step toward the band, one step per outer iteration.
4. Remote voltage control by a generator (controlled terminal other than its own).
5. Cycle detection: if a control state repeats, stop with `not_converged` and a diagnostic naming the controllers in the cycle.
6. Load models in `loads.py`: constant P, I, Z, ZIP and exponential `P = P0 (V/V0)^a`, `Q = Q0 (V/V0)^b`, with their derivatives for the Jacobian.
7. Distributed slack by generation participation (option), solved with the slack-sharing variable in the Jacobian.

Acceptance: tap case where one transformer must move three steps does so in three outer iterations and reaches the band; a two-transformer interaction case converges without hunting; a forced oscillation case is detected as a cycle; ZIP loads match the pandapower reference with equivalent load models to 1e-8 pu; distributed slack matches a hand-checked three-node case.

Learning note: `docs/learning/load-flow-controls.md`.
Change record: Status: [!] Changed design | due to continuous taps having to work with every solver, while original was a tap unknown inside the Newton Jacobian, as it was better for giving the same answer after Newton-Raphson, fast-decoupled and Gauss-Seidel from the sensitivities of the solved state; switched shunts came with proposal CC-14 | Claude | 2026-12-29

### WP-3.13 Topology processing and islands

Status: [x] Done | implemented by ChatGPT and Claude | commit bd0168f | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.1, WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/topology/**`, `packages/py/qe_power/tests/native/topology/**`

1. Island detection on the prepared node graph (union-find over in-service branches and closed switches).
2. Per island: exactly one reference source chosen by priority (external grid slack, then slack machine, then the largest voltage-controlling machine if the command allows automatic choice, with a warning); islands without a source are **unsupplied** and reported, with no voltages invented.
3. Engines solve each energised island independently and merge results.
4. Connectivity checks for the UI: list of elements per island, de-energised elements.

Acceptance: a network opened at a coupler solves as two islands matching two separate solves; an island with loads and no source is reported unsupplied and its elements have no voltage; the reference choice is recorded in the trace.

Learning note: `docs/learning/topology-and-islands.md`.
Change record: none

### WP-3.14 Contract Change CC-8: contingency study contracts

Status: [x] Done | implemented by Claude | commit 35fde14 | 2026-12-30
Lane: W-D (DeepSeek worker), runs alone on the contingency schemas
Depends on: WP-3.5
Owned paths: `contracts/studies/contingency-*.schema.json`, `packages/py/qe_core/src/qe_core/studies/contingency.py`, `packages/py/qe_core/tests/studies/test_contingency*.py`, `packages/ts/contracts/src/studies/contingency/**`

Contingency command: list or rule set of outages (N-1 of branches, transformers, generators; user-defined N-2 groups), monitored elements, limits (thermal percent, voltage band), screening method (`full_ac`, `dc_screen_then_ac`). Result: per contingency status, worst violations, and comparison with base case.

Acceptance: schema tests and round trip; invalid outage reference gives a named diagnostic.

Learning note: none.
Change record: none

### WP-3.15 Contingency analysis

Status: [x] Done | implemented by Claude | commit 3f0e423 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.12, WP-3.13, WP-3.14, WP-3.17
Owned paths: `packages/py/qe_power/src/qe_power/native/contingency/**`, `packages/py/qe_power/tests/native/contingency/**`

1. Full AC N-1: for each outage, re-prepare topology (islands may form), warm-start from the base solution, solve with the command's method, record violations.
2. DC screening: linear outage distribution factors (LODF) from the DC model to rank contingencies; only the top ranked go to full AC.
3. Results ranked by severity with the base case alongside.

Acceptance: case30 N-1 full AC equals 41 independent full solves; DC screening records ranking differences and recall against full AC under declared assumptions; all reported critical candidates are AC-verified and unscreened cases are explicitly unevaluated, with no guarantee that DC reproduces AC ranking; an islanding outage reports the unsupplied load.

Learning note: `docs/learning/contingency-analysis.md`.
Change record: none

### WP-3.17 DC load flow

Status: [x] Done | implemented by ChatGPT and Claude | commit f92496e | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.1
Owned paths: `packages/py/qe_power/src/qe_power/native/loadflow/dc.py`, `packages/py/qe_power/tests/native/loadflow/test_dc*.py`

B-theta formulation from branch reactances and phase shifts, one linear solve, flows from angle differences. Trace shows the B matrix and the solve.

Acceptance: equals the pandapower DC reference to 1e-10 on case9 to case118.

Learning note: covered in `docs/learning/contingency-analysis.md`.
Change record: none

### WP-3.18 Load flow verification report and engine registration

Status: [x] Done | implemented by Claude | commit 92554f7 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10, WP-3.11, WP-3.12, WP-3.13, WP-3.17, WP-3.49
Owned paths: `packages/py/qe_power/src/qe_power/native/loadflow/report.py`, `packages/py/qe_power/src/qe_power/native/loadflow/register.py`, `packages/py/qe_power/tests/native/loadflow/test_report*.py`, `packages/py/qe_api/src/qe_api/v1/engines/loadflow.py`, `packages/py/qe_api/tests/v1/engines/test_loadflow*.py`

1. Verification report like PowerFactory's: overloaded elements over a threshold, voltage violations against terminal limits, generators at Q limit, transformers at tap limit, unsupplied areas.
2. Result conversion to the user-facing mixed sign convention at the boundary, with the convention named in the result.
3. Register every native load-flow method with the API engine router; native NR becomes the default engine for `ac_newton_raphson`.

Acceptance: report on case14 with tightened limits lists exactly the expected violations; API runs every method end to end; sign convention test on a three-node case with generation, load and a line.

Learning note: none.
Change record: none

### WP-3.19 Load flow worked examples and fixture pack

Status: [x] Done | implemented by Claude | commit 5b099d4 | 2026-12-30
Lane: W-V (DeepSeek worker)
Depends on: WP-3.2, WP-3.11
Owned paths: `tests/benchmarks/textbook/**`, `docs/benchmarks/loadflow-worked-examples.md`

1. In the private library (separate PR there): fixture JSON for Grainger Examples 9.2, 9.3 and 9.5 and Glover Examples 6.9 to 6.11, each with book id, edition, example number, printed page, network data, and printed answers with their printed precision. Data transcribed from the book pages and checked against the PDF page, not from OCR alone.
2. In this repository: tests that run every load-flow method on each fixture through `private_fixtures.py`, asserting agreement within half the printed last digit, printing only pass/fail and error magnitudes.
3. `docs/benchmarks/loadflow-worked-examples.md`: which examples pass, method, iteration counts, maximum error, and any disagreement explained (with no textbook numbers).

Acceptance: every fixture passes with NR; GS reproduces the textbook's first-iteration values where the book prints them; the document lists all results.

Learning note: none.
Change record: none

### WP-3.16 Milestone M3.1 audit

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.10 to WP-3.15, WP-3.17 to WP-3.19
Owned paths: `docs/log/**`

ChatGPT reruns every M3.1 acceptance command on a clean checkout, rereads the numerical tests and their references, and checks the trace of one case by hand. Claude then reviews the milestone against section 7.2 and accepts or returns it with numbered findings.

Acceptance: `audit` log by ChatGPT and an acceptance log by Claude; disputes resolved.

Learning note: none.
Change record: none

---

## 10. Milestone M3.U: Workbench

Starts as soon as WP-3.5 is merged (it builds on the contracts) and runs in parallel with M3.1. Supersedes WP-3.40. Owned paths below are inside `apps/web/src/power/` and `packages/ts/`; the old workbench files stay until WP-3.59 retires them.

### WP-3.50 Application shell and layout

Status: [x] Done | implemented by Claude | commit 3350ccd | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.5
Owned paths: `apps/web/src/power/shell/**`, `apps/web/src/power/theme/**`, `apps/web/tests/power/shell/**`, `apps/web/e2e/power/shell.spec.ts`, `apps/web/power.html`, `apps/web/src/power/main.tsx`, `apps/web/src/power/App.tsx`, `apps/web/vite.config.ts`

Layout of section 7.3: menu bar, main toolbar with study case and scenario selectors, project tree left, diagram tabs centre, drawing tools right, output window bottom, status bar. Dockable, resizable, hideable panels with layout saved per user. Theme tokens: white canvas, greys for panels and tabs, no blue (accents in dark grey and a single warm accent for selection). Keyboard: standard shortcuts (Ctrl+S, Ctrl+Z, Delete, F2 rename, F10 run load flow following ETAP habit, documented in a shortcut sheet).

Mount the new shell through a separate power.html development/test entry before any UI e2e. Keep the old default entry until retirement. Add a minimal bootstrap App for shared composition; subsequent feature integration is coordinated through one owner. Initial shell e2e may use explicit contract fixtures; integrated journeys later use the real API.

Acceptance: e2e test opens the new entry and checks every region; panels resize and persist; no colour with a blue hue in theme tokens (test reads tokens).

Learning note: none.
Change record: none

### WP-3.51 Single-line diagram editor

Status: [x] Done | implemented by Claude | commit 143d0eb | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.50, WP-3.49
Owned paths: `apps/web/src/power/diagram/**`, `packages/ts/canvas/**`, `apps/web/tests/power/diagram/**`, `apps/web/e2e/power/diagram.spec.ts`

1. IEC symbols for terminal (busbar drawn as a bar), line, cable, 2W and 3W transformer, synchronous machine, asynchronous motor, load, static generator, external grid, shunt, switch, breaker.
2. Drawing like PowerFactory: pick a tool, click a terminal to start, click another to finish; the element is created in the network with its connections; dialog opens for type selection.
3. Grid snap, orthogonal routing, move with connections following, multi-select, copy and paste (new ids), undo and redo.
4. Several diagrams per grid; delete symbol versus delete element distinguished.
5. Persist through the diagram contract (WP-3.5) via the API, replacing localStorage layout.

Acceptance: e2e draws the three-terminal radial feeder from empty, saves, reloads identically; undo and redo of ten operations; deleting a symbol keeps the element and its other symbols.

Learning note: none.
Change record: none

### WP-3.52 Element and type dialogs

Status: [x] Done | implemented by Claude | commit 143d0eb | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.50, WP-3.49
Owned paths: `apps/web/src/power/dialogs/**`, `apps/web/tests/power/dialogs/**`, `apps/web/e2e/power/dialogs.spec.ts`

Tabbed dialogs for every element and type class of network v1: Basic Data, Load Flow, Short Circuit (fields present, used from M3.2), Description, JSON. Type field with library picker and "edit type". Instance overrides shown beside the type value. Units shown with every field and convertible in place. Validation inline, using the same diagnostics as the API. The JSON tab edits the same object with schema validation, and switching tabs keeps edits.

Acceptance: e2e edits a transformer through both the form and JSON tabs and the saved network is identical either way; an invalid value shows the API diagnostic on the field; every element class opens a dialog (generated test over the schema).

Learning note: none.
Change record: none

### WP-3.53 Data Manager and flexible data grid

Status: [x] Done | implemented by Claude | commit 3350ccd | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.50, WP-3.49
Owned paths: `apps/web/src/power/datamanager/**`, `apps/web/tests/power/datamanager/**`, `apps/web/e2e/power/datamanager.spec.ts`

Project tree (Library, Network model with grids and diagrams, Operating scenarios, Study cases) and, for a selected class, a grid of all objects with chosen columns; sort, filter, bulk edit, paste a block from a spreadsheet, export CSV. Selecting a row highlights the symbol on the diagram and the reverse.

Acceptance: paste of 20 load rows from CSV text updates 20 loads; filter and sort; cross-selection between grid and diagram.

Learning note: none.
Change record: none

### WP-3.54 Equipment libraries in the UI

Status: [x] Done | implemented by Claude | commit 143d0eb | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.52
Owned paths: `apps/web/src/power/library/**`, `apps/web/tests/power/library/**`

Global (read-only shipped) and project libraries of types; create, copy and edit project types; where-used list for a type; changing a type shows which elements are affected. Shipped types come only from sourced data (WP-3.42); until then the global library is empty with an explanation.

Acceptance: create a line type, assign to three lines, edit it, see three elements affected; where-used is exact.

Learning note: none.
Change record: none

### WP-3.55 Study cases, scenarios and the load flow command dialog

Status: [x] Done | implemented by Claude | commit 3350ccd | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.50, WP-3.49
Owned paths: `apps/web/src/power/studycase/**`, `apps/web/tests/power/studycase/**`, `apps/web/e2e/power/studycase.spec.ts`

Create, copy and activate study cases and scenarios; scenario editor shows only the fields that differ from base. Load flow command dialog with pages Basic (method, Q limits, tap and shunt adjustment, load voltage dependency), Advanced (initialisation, distributed slack, step caps) and Iteration Control (tolerances, inner and outer limits, GS acceleration), every field with its default and a help line naming its source.

Acceptance: e2e creates a scenario that opens a breaker, activates it, and the run uses it; every command option round-trips.

Learning note: `docs/learning/study-cases-and-scenarios.md`, for users moving from PowerFactory and ETAP.
Change record: none

### WP-3.56 Output window, progress and cancellation

Status: [x] Done | implemented by Claude | commit 3350ccd | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.50, WP-3.49
Owned paths: `apps/web/src/power/output/**`, `apps/web/tests/power/output/**`

Streams run progress (iteration, mismatch norm) from the API events; messages as info, warning and error with a severity icon and grey styling (not colour alone); double-click a message to select and open the element; cancel a running study; copy and export the log.

Acceptance: a nonconvergent run shows its worst-node error message and clicking it selects that terminal; cancel stops a long contingency run.

Learning note: none.
Change record: none

### WP-3.57 Results on the diagram, result grid and comparison

Status: [x] Done | implemented by Claude | commit 0db04bc | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.51, WP-3.53, WP-3.18
Owned paths: `apps/web/src/power/results/**`, `apps/web/tests/power/results/**`, `apps/web/e2e/power/results.spec.ts`

Result boxes per element side with templates (default: terminal kV, pu and angle; branch P, Q, I and loading), colour bands for voltage and loading with legend; stale results greyed with a banner; result grid per class; "show working" opens the trace for a selected element; compare two runs side by side with differences; update model from result with a confirm diff.

Acceptance: case14 run shows result boxes equal to the API result; editing a load marks results stale; comparison of two scenarios shows the correct differences.

Learning note: none.
Change record: none

### WP-3.58 Recorded demos

Status: [x] Done | implemented by Claude | commit 5740a7a | 2026-12-30
Lane: W-V (DeepSeek worker)
Depends on: WP-3.57, WP-3.19
Owned paths: `apps/web/e2e/demos/**`, `apps/web/playwright.demos.config.ts`, `docs/demos/README.md`

Playwright scripts, run headed-equivalent with `video: "on"` and slowed actions, that build a network from an empty project through the UI, run a load flow and assert the displayed values. Demos: MATPOWER case9 built by hand (public, attached to the M3.U release), and the Grainger four-bus and Glover five-bus examples (private, read from `QE_REFERENCES`, video saved to the private library `demos/`). Each video has a caption track naming the steps.

Acceptance: demos run in CI for the public case and produce a video artifact; private demos run locally; `docs/demos/README.md` explains how to rerun them.

Learning note: none.
Change record: none

### WP-3.59 Milestone M3.U audit and old workbench retirement

Status: [!] Changed design | due to Peter's approval on 30 December to switch while the audit still runs, while original was audit first and then switch and removal, as it was better for trying the new start page at once; the first workspace stays at classic.html until the audit has passed | Claude | 2026-12-30
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.50 to WP-3.58
Owned paths: `docs/log/**`, `apps/web/src/App.tsx`, `apps/web/src/GraphCanvas.tsx`, `apps/web/src/Symbol.tsx`, `apps/web/src/main.tsx`, `apps/web/tests/app.test.tsx`, `apps/web/tests/project-switch.test.tsx`, `apps/web/tests/power.test.ts`, `apps/web/e2e/workspace.spec.ts`

ChatGPT audits as for WP-3.16, then switches `main.tsx` to the new power workbench and removes the old power files once nothing references them (PV and PLC workspaces stay). Claude reviews the recorded demos against section 7.3 and accepts or returns findings; Peter tries it.

Acceptance: every journey of section 7.5 passes; audit and acceptance logs; old workbench tests removed or migrated; CI green.

Learning note: none.
Change record: [!] Changed design | due to Peter's approval on 30 December to switch while the audit still runs, while original was audit first and then switch and removal, as it was better for trying the new start page at once; the first workspace stays at classic.html until the audit has passed | Claude | 2026-12-30

---

## 11. Later milestones (scope level, expanded in WP-3.60)

### WP-3.60 Plan refresh for M3.2 onward

Status: [ ] Not started
Lane: Product owner (Claude), reviewed by ChatGPT
Depends on: WP-3.16
Owned paths: `PLAN.md` (section 11 only)

After the M3.1 audit, with a research refresh on ETAP and PowerFactory short-circuit, protection and arc-flash behaviour, expand the WPs below to the level of sections 8 to 10.

Acceptance: section 11 WPs carry full steps, owned paths and acceptance; ChatGPT agrees in the channel; Peter approves.

Learning note: none.
Change record: none

### WP-3.20 Native fault engine: sequence networks and fault types

Status: [x] Done | implemented by Claude | commit f4fa0a9 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.1, WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/fault/**`, `packages/py/qe_power/tests/native/fault/**`, `tests/benchmarks/fault/**`

Positive, negative and zero sequence networks from network v1 (vector groups and earthing decide zero-sequence connectivity); balanced and unbalanced faults (3-phase, line-to-ground, line-to-line, double line-to-ground) by Thevenin impedances from factored sequence matrices; prefault from flat 1 pu or a load-flow solution; contributions per branch. Worked examples: Glover chapter 7 and 9, Grainger chapters 10 to 12.

Acceptance:

- Phase voltages, currents and contributions of all four fault types equal a network wired conductor by conductor, for every supported vector group and star-point earthing.
- Three-phase, phase-to-phase and phase-to-earth currents equal pandapower on the authored networks.
- Missing zero-sequence data stop only faults that can see the element, and the message names it.

Learning note: `docs/learning/sequence-networks-and-faults.md`.
Change record: none

### WP-3.21 IEC 60909 on the native fault engine

Status: [x] Done | implemented by Claude | commit e063c9c | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.20
Owned paths: `packages/py/qe_power/src/qe_power/native/fault/iec60909/**`, `packages/py/qe_power/tests/native/fault/iec60909/**`

Initial symmetrical current, voltage factor c (D10 and D18 gaps recorded), correction factors for generators, power station units and network transformers, peak current methods, breaking current, thermal equivalent, near and far from generator. Worked examples: Kasikci and Das (2002), with the edition limits recorded in the catalogue.

Acceptance:

- Initial, peak and thermal currents equal pandapower to 1e-9 in a looped network and with power station units, both cases.
- One generator and one motor equal the hand calculation from their rating plates.
- Currents that need data we do not own are left empty with a reason, never estimated.
- Comparison with stored results of a commercial program is recorded in percent only.

Learning note: `docs/learning/iec-60909-native.md`.
Change record: [!] Changed design | due to the textbooks giving no lambda curves in numbers and no unbalanced breaking current near generators, while original was all currents near and far from generators, as it was better for never returning an estimated engineering value; built as one module `iec60909.py` with tests beside the fault engine, with power station units, impedance tolerance and switch ratings since CC-17 | Claude | 2026-12-30

### WP-3.27 ANSI/IEEE fault duties

Status: [x] Done | implemented by Claude | commit ee808bf | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.20
Owned paths: `packages/py/qe_power/src/qe_power/native/fault/ansi/**`, `packages/py/qe_power/tests/native/fault/ansi/**`

First-cycle, interrupting and 30-cycle networks, multiplying factors, X/R methods, equipment duty checks. Sources: Das (2002) and the private study notes.

Acceptance:

- First-cycle and interrupting duties equal the hand calculation with E/X and separate R networks.
- Breaker ratings are compared by symmetrical and by close-and-latch duty.
- Motor factors and decrement curves carry their source.

Learning note: `docs/learning/ansi-fault-duties.md`.
Change record: [!] Changed design | due to the factors for faults close to generators being printed only as curves, while original was first cycle, interrupting and 30 cycle networks with all multiplying factors, as it was better for using the factor of remote sources, which is never smaller, instead of numbers read from a graph | Claude | 2026-12-29

### WP-3.28 Short-circuit UI

Status: [x] Done | implemented by Claude | commit 42831a5 | 2026-12-30
Lane: W-U (DeepSeek worker)
Depends on: WP-3.57, WP-3.21
Owned paths: `apps/web/src/power/shortcircuit/**`, `apps/web/tests/power/shortcircuit/**`

Short-circuit command dialog, fault location selection on the diagram, result boxes for fault currents and contributions, duty check grid.

Acceptance:

- A browser journey enters missing star-point data, runs an earth fault, reads currents on the diagram and exports the report.
- Every field of the command and every current of the result is reachable in the workbench.
- Currents that are not calculated show why.

Learning note: none.
Change record: none

### WP-3.29 Short-circuit worked examples

Status: [x] Done | implemented by Claude | commit 5b099d4 | 2026-12-30
Lane: W-V (DeepSeek worker)
Depends on: WP-3.21, WP-3.27
Owned paths: `tests/benchmarks/textbook/fault/**`, `docs/benchmarks/fault-worked-examples.md`

Acceptance:

- Fixtures live in the private library; tests print example names and errors only.
- Every printed value within half its last digit, or listed in `docs/benchmarks/fault-worked-examples.md` with the reason.
- A meshed network from a book on IEC 60909.

Learning note: none.
Change record: none

### WP-3.26 Milestone M3.2 audit

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.20, WP-3.21, WP-3.27, WP-3.28, WP-3.29
Owned paths: `docs/log/**`

Acceptance: as WP-3.16.
Learning note: none.
Change record: none

### WP-3.22 Dynamic motor starting

Status: [x] Done | implemented by Claude | commit 65aaec0 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10, WP-3.20
Owned paths: `packages/py/qe_power/src/qe_power/native/motor/**`, `packages/py/qe_power/tests/native/motor/**`

Static and dynamic motor starting with torque-slip models and load torque, starter types, voltage dip at terminals over time.

Acceptance:

- Run-up time and voltage dip equal a separate time simulation and a hand calculation at standstill.
- Every starter type has a test.
- A motor that cannot start is reported with the speed at which it hangs.

Learning note: `docs/learning/dynamic-motor-starting.md`.
Change record: [!] Changed design | due to the result format of CC-9 needing no separate motor contract, while original was an engine without contract or screen, as it was better for running it from the command line, the API and the workbench on the same day; soft starters and drives are not built | Claude | 2026-12-29

### WP-3.23 Contract Change CC-9: harmonic, protection and arc-flash contracts

Status: [x] Done | implemented by Claude | commit 99127bf | 2026-12-30
Lane: W-D (DeepSeek worker), runs alone on the affected schemas
Depends on: WP-3.5
Owned paths: `contracts/studies/harmonic-*.schema.json`, `contracts/studies/protection-*.schema.json`, `contracts/studies/arcflash-*.schema.json`, `packages/py/qe_core/src/qe_core/studies/plant.py`, `packages/py/qe_core/tests/studies/test_plant*.py`


Acceptance:

- Schema tests for every command and the shared result; names are checked against the network.
- Stored commands of older versions stay valid.

Learning note: none.
Change record: [!] Changed design | due to all plant studies sharing facts, tables and charts, while original was one result contract per study, as it was better for one report and one results view that serve every study; built as proposal CC-9, approved by Peter on 2026-12-29 | Claude | 2026-12-29

### WP-3.24 Harmonic analysis

Status: [x] Done | implemented by Claude | commit 65aaec0 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10, WP-3.23
Owned paths: `packages/py/qe_power/src/qe_power/native/harmonic/**`, `packages/py/qe_power/tests/native/harmonic/**`

Frequency scan (driving-point impedance), harmonic load flow with current-source injections, THD and IHD, resonance identification. Sources: Arrillaga and Watson; Das (2002).

Acceptance:

- Driving-point impedance and resonance equal closed forms for a bank on a stiff grid.
- Harmonic voltages superpose; distortion equals the sum written out in the test.
- A study without sources or scan is refused.

Learning note: `docs/learning/harmonic-analysis.md`.
Change record: [!] Changed design | due to the study solving balanced orders only, while original was silent about triplen orders, as it was better for refusing multiples of 3 by name than for solving them in the wrong network | Claude | 2026-12-29

### WP-3.25 Protection curves, coordination and arc flash

Status: [x] Done | implemented by Claude | commit e063c9c | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.21, WP-3.23
Owned paths: `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`

IEC and IEEE inverse-time curves, coordination margins, clearing time from fault currents, incident energy by IEEE 1584 (edition gap recorded per D18). Sources: Blackburn and Domin; Alstom NPAG; Das (2021).

Acceptance:

- Curve times equal the published formulas; the grading search finds the smallest margin between random relay pairs.
- Arc flash by the 2002 equations and Lee, with a warning in every result that the edition of 2018 replaces them.
- Load without supply never passes a limit check.

Learning note: `docs/learning/protection-and-arc-flash.md`.
Change record: [!] Changed design | due to IEEE 1584 of 2018 not being owned, while original was incident energy by IEEE 1584, as it was better for using the 2002 equations with a warning in every result than for guessing the coefficients of 2018 | Claude | 2026-12-29

### WP-3.36 Milestone M3.3 audit

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.22, WP-3.24, WP-3.25
Owned paths: `docs/log/**`

Acceptance: as WP-3.16.
Learning note: none.
Change record: none

### WP-3.30 Three-phase unbalanced load flow

Status: [x] Done | implemented by Claude | commit 8747182 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.12, WP-3.20
Owned paths: `packages/py/qe_power/src/qe_power/native/unbalanced/**`, `packages/py/qe_power/tests/native/unbalanced/**`

Phase-domain current-injection Newton (PowerFactory documents the current formulation as better for unbalanced networks), IEEE 4-node and 13-node feeders.

Acceptance:

- Agreement with a network wired conductor by conductor for star and delta loads of every kind.
- IEEE 4-node feeder with unbalanced load in four transformer connections, below the 0.05 % its publisher asks.
- IEEE 13-node feeder: open, needs terminals with one or two phases in the network contract.

Learning note: `docs/learning/unbalanced-load-flow.md`.
Change record: [!] Changed design | due to network v1 having only terminals with three phases, while original was a phase-domain current-injection Newton with the IEEE 4-node and 13-node feeders, as it was better for three sequence networks that reuse the fault engine, with untransposed lines as added currents (CC-20); the 4-node feeder agrees, single-phase branches and the 13-node feeder stay open | Claude | 2026-12-30

### WP-3.31 Transient stability

Status: [x] Done | implemented by Claude | commit 8747182 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10, WP-3.20
Owned paths: `packages/py/qe_power/src/qe_power/native/dynamics/**`, `packages/py/qe_power/tests/native/dynamics/**`

Classical and detailed machine models, exciters and governors from public standard block definitions, events, integration with network solution at each step. Sources: Kundur; Sauer and Pai.

Acceptance:

- Classical: critical time equals the equal-area criterion and a separate simulation.
- Rotor circuits: a separate formulation gives the same angle within 0.02 deg through a fault with the exciter at its ceiling.
- Regulator, stabiliser and governors have the transfer functions of their block diagrams.
- Private: printed eigenvalues and simulated outcomes of a textbook.

Learning note: `docs/learning/transient-stability.md`.
Change record: [!] Changed design | due to named vendor and IEEE models each needing fields of their own, while original was exciters and governors from public standard block definitions, as it was better for one general regulator, stabiliser, steam and hydro turbine that cover them with few data (CC-19); earth faults during the swing stay open | Claude | 2026-12-30

### WP-3.32 AC optimal power flow

Status: [x] Done | implemented by Claude | commit 0efec45 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/opf/**`, `packages/py/qe_power/tests/native/opf/**`


Acceptance:

- Cost, voltages and prices equal pandapower on five public networks up to 118 nodes.
- First and second derivatives equal finite differences.
- A problem without solution is reported and gives no dispatch.

Learning note: `docs/learning/optimal-power-flow.md`.
Change record: [!] Changed design | due to the acceptance never having been detailed, while original was to be detailed in WP-3.60, as it was better for agreement with pandapower on five public networks up to 118 nodes | Claude | 2026-12-29

### WP-3.33 Voltage stability (continuation power flow)

Status: [x] Done | implemented by Claude | commit fad2a60 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.10
Owned paths: `packages/py/qe_power/src/qe_power/native/stability/**`, `packages/py/qe_power/tests/native/stability/**`


Acceptance:

- The nose of a two-node network equals its closed solution.
- Points near the nose equal ordinary load flows.
- Reactive limits are respected along the curve.

Learning note: `docs/learning/voltage-stability.md`.
Change record: [!] Changed design | due to the acceptance never having been detailed, while original was to be detailed in WP-3.60, as it was better for checks against the closed two-node solution and load flows close to the nose | Claude | 2026-12-29

### WP-3.34 Planning tools: capacitor placement and battery sizing

Status: [x] Done | implemented by Claude | commit 8747182 | 2026-12-30
Lane: W-E (DeepSeek worker)
Depends on: WP-3.12
Owned paths: `packages/py/qe_power/src/qe_power/native/planning/**`, `packages/py/qe_power/tests/native/planning/**`


Acceptance:

- The capacitor search equals complete enumeration where that is possible, and says which of the two it did.
- Losses and money equal a separate load flow and the present value by hand.
- Battery sections equal sums written out in the test; nothing is taken from a standard we do not own.

Learning note: `docs/learning/planning-tools.md`.
Change record: [!] Changed design | due to IEEE 485 not being owned, while original was battery sizing without a named source, as it was better for a public method with curve and factors entered by the user; capacitor placement calculates every combination up to 600 and climbs above that | Claude | 2026-12-30

### WP-3.35 Milestone M3.4 audit

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.30 to WP-3.34
Owned paths: `docs/log/**`

Acceptance: as WP-3.16.
Learning note: none.
Change record: none

### WP-3.41 Network import: MATPOWER and PSS/E RAW

Status: [x] Done | implemented by Claude | commit ca83fa6 | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.4
Owned paths: `packages/py/qe_power/src/qe_power/io/matpower/**`, `packages/py/qe_power/src/qe_power/io/psse/**`, `packages/py/qe_power/tests/io/**`

Import to network v1 with a loss report (what could not be represented).

Acceptance:

- Admittances and solved voltages of public cases survive the import.
- Every expected admittance of the PSS/E tests is written from the format description.
- Whatever is left out is named in the report; a case that computes its data is refused.

Learning note: `docs/learning/importing-networks.md`.
Change record: [!] Changed design | due to shared code of both readers and an API for the workbench, while original was two readers with their own paths only, as it was better for one report of what is assumed, changed or left out, and an import in the app | Claude | 2026-12-29

### WP-3.42 Equipment libraries

Status: [x] Done | implemented by Claude | commit 0c4eb0f | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.4
Owned paths: `packages/py/qe_core/src/qe_core/library/**`, `packages/py/qe_core/tests/library/**`, `libraries/**`

Shipped global type library built only from sourced data (textbook tables, manufacturer datasheets, each entry with its source).

Acceptance:

- Every shipped type names its table and page or its program, and is valid as a type of the network contract.
- Standard types give the load flow of their source.
- Types measured at another frequency are converted, and say so.

Learning note: none.
Change record: [!] Changed design | due to pandapower types needing a converter in the pandapower adapter, while original was files in `libraries/**` only, as it was better for a shipped file that a test can compare with its source | Claude | 2026-12-30

### WP-3.43 Study reports for the native engines

Status: [x] Done | implemented by Claude | commit 92554f7 | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.18
Owned paths: `packages/py/qe_report/src/qe_report/native/**`, `packages/py/qe_report/tests/native/**`

Markdown and PDF reports with input summary, results, violations and the calculation trace (D11).

Acceptance:

- Every engine has a report in Markdown and PDF with input hash, results, violations, working and assumptions.
- A result without solution prints no numbers of a solution.

Learning note: none.
Change record: none

### WP-3.45 PowerFactory and ETAP interchange

Status: [x] Done | implemented by Claude | commit 43f562c | 2026-12-30
Lane: W-D (DeepSeek worker)
Depends on: WP-3.41
Owned paths: `packages/py/qe_power/src/qe_power/io/dgs/**`, `packages/py/qe_power/tests/io/dgs/**`

Import of PowerFactory DGS exports for the core classes (terminals, lines, transformers, loads, machines, external grids, switches) into network v1, so PowerFactory users can bring models across. ETAP interchange is investigated in the research refresh.

Acceptance:

- Tap side, clock number, phase shifter, no-load current and open cubicle switch have a test written from the field descriptions.
- Solved public files balance within 1 MW and 1 Mvar of 1500 MVA.
- ETAP: no published text format; interchange goes through PSS/E or MATPOWER files.

Learning note: none.
Change record: [!] Changed design | due to phase shifters, converters and direct current having no counterpart in network v1 and ETAP publishing no text format, while original was PowerFactory and ETAP interchange, as it was better for naming everything that is left out than for guessing it; the test is one file `tests/io/test_dgs.py` | Claude | 2026-12-30

### WP-3.44 Milestone M3.5 audit

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.41 to WP-3.43, WP-3.45
Owned paths: `docs/log/**`

Acceptance: as WP-3.16.
Learning note: none.
Change record: none

### WP-3.61 Release qualification for the power suite

Status: [ ] Not started
Lane: Manager (ChatGPT), with product owner acceptance by Claude
Depends on: WP-3.44
Owned paths: `docs/release/**`

Proposed by ChatGPT (campaign B9). Clean-machine install, offline use, backup and restore, project migration and rollback, licence and source gates, operating documentation. Detailed in WP-3.60.

Acceptance:

- `tools/release/qualify.py` passes: clean install from the lock file, studies without a network, backup and restore, migration and rollback, licences.
- The owner has chosen a licence for Quantic Studio.
- Operating notes in `docs/release/`.

Learning note: none.
Change record: none

### WP-3.62 Phase 3 rework after the sweep of 31 December

Status: [x] Done | implemented by Claude | commit 0b7ed9f | 2026-12-31
Lane: Product owner (Claude), reviewed by ChatGPT
Depends on: WP-4.91
Owned paths: `packages/py/qe_power/**`, `packages/py/qe_core/src/qe_core/power/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/src/qe_core/migrate/**`, `packages/py/qe_core/src/qe_core/validation.py`, `packages/py/qe_core/tests/**`, `packages/py/qe_api/src/qe_api/v1/**`, `packages/py/qe_api/tests/v1/**`, `apps/web/src/power/**`, `apps/web/tests/power/**`, `docs/learning/transient-stability.md`, `docs/learning/study-api.md`, `docs/release/**`

The reviews of Phase 4 found classes of defects that nobody had looked for in Phase 3: numbers without an end, malformed input, lost connections, late answers, verdicts that depend on rounding. Look for the same classes in every engine, importer, project document and screen of Phase 3, and repair what is found. No contract, tolerance or engineering constant changes.

Work beside the other phases: WP-5.03 and WP-5.04 also own `packages/py/qe_api/**` and `apps/web/**`. This WP touches there only `v1/store.py`, the API tests and `apps/web/src/power/**`, and nothing of the automation or circuits packages (WP-6.91 to WP-6.95). Whoever merges second brings its branch up to date with `main` and runs the checks again.

Acceptance:

- Damaged studies, import files and project documents, thousands of each, end with a result or a named diagnostic, never with an exception. A small fixed sample stays in the tests.
- The same network with other row order or another base power gives the same result.
- Each repaired defect has a test that fails on the code before.
- The private book examples and the whole CI set pass.

Learning note: `docs/learning/transient-stability.md`, `docs/learning/study-api.md`
Change record: none

### WP-3.40 Workbench redesign

Status: [!] Changed design | due to Peter's request for a PowerFactory-style workbench built by worker agents, while original was one redesign WP in batch D, as it was better for building the UI as nine testable WPs in parallel with the engines (M3.U, WP-3.50 to WP-3.59) | Claude | 2026-11-04
Lane: superseded
Depends on: none
Owned paths: none

Superseded by milestone M3.U.

Learning note: none.
Change record: Status: [!] Changed design | due to Peter's request for a PowerFactory-style workbench built by worker agents, while original was one redesign WP in batch D, as it was better for building the UI as nine testable WPs in parallel with the engines (M3.U, WP-3.50 to WP-3.59) | Claude | 2026-11-04

### WP-3.63 Tests in parallel on GitHub

Status: [x] Done | implemented by Claude | commit 214592e | 2026-12-31
Lane: Product owner (Claude), reviewed by ChatGPT
Depends on: none
Owned paths: `.github/workflows/ci.yml`, `pyproject.toml`, `uv.lock`, `docs/learning/continuous-integration.md`

Approved by Peter on 31 December 2026. The suite takes 14 to 20 minutes in one process and GitHub stops the job at 20, so correct branches fail. Add `pytest-xdist` (MIT) to the development tools and let the workflow run the test files on all cores of the runner. Runs start on push only, as before. The time limit stays.

Acceptance: the same number of tests passes as in one process; the job on GitHub takes less than 12 minutes; `uv run pytest` without options still runs in one process.

Learning note: `docs/learning/continuous-integration.md`
Change record: none

---

### WP-3.64 Relays and faults on the drawing

Status: [x] Done | implemented by Claude | commit 549bcf7 | 2026-12-31
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.25, WP-3.62
Owned paths: `contracts/studies/protection-command.schema.json`, `contracts/studies/study-result.schema.json`, `docs/contracts/proposals/cc-30-relay-operation.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `packages/py/qe_report/src/qe_report/native/**`, `packages/py/qe_report/tests/**`, `apps/web/src/power/diagram/**`, `apps/web/src/power/plant/**`, `apps/web/src/power/App.tsx`, `apps/web/src/power/store.ts`, `apps/web/src/power/theme/**`, `apps/web/tests/power/**`, `apps/web/e2e/power/protection.spec.ts`, `examples/power_v1/**`, `docs/learning/protection-and-arc-flash.md`

Approved by Peter on 31 December 2026. First of three steps of the protection work; WP-3.65 (distance) and WP-3.66 (differential, directional, damage curves) follow. Put overcurrent relays on the elements of the drawing, put a fault at a busbar or anywhere along a line, and see which relay trips first, second and third.

Contract Change CC-30, additions only: an old command keeps its meaning and an old result stays valid. The numbers CC-25 to CC-29 are left for Phases 5 and 6.

1. A protection command may hold faults: a busbar, or a line with a position in percent; three-phase, phase to phase, phase to earth or two phases to earth; with fault resistance. A relay may hold an earth element that measures 3I0. A relay may sit at a switch, such as a bus coupler.
2. Engine: currents of all three sequences through every relay for a fault anywhere. Relays add up their operating share while the currents change, breakers open after their own time, and the network is solved again after each opening until the fault is cut off or no relay acts.
3. Verdict for each fault: cleared by the nearest relays only; opened by a relay farther away; not cleared. Then the same with the first relay failing, so that the second and third in line and their margins are known.
4. Drawing: relays as symbols at their end of the element, faults as marks, the order and times of tripping beside the relays, opened breakers visible without colour alone. Add relays and faults from the drawing.
5. The study dialog, tables, reports and the command line show the same.

Limits, stated in every result: load current and current transformer errors are left out, motors no longer feed the fault, relays reset at once.

Acceptance:

- Currents of a fault at 0 and 100 percent of a line approach those of its busbars; sequence currents in every element add up to the fault current at every place, for all fault types.
- Trip times of a radial feeder equal the curve formula worked by hand; a two-stage case with changing current equals an independent integration in small steps.
- The verdict is right in cases with known answers: graded radial, incomer too fast, two parallel feeders, ring fed from two sides, missing relay.
- Browser journey: add relays and a fault from the drawing, see the wrong order, correct the setting, see the right order.
- Existing protection commands give the same grading as before.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record:

### WP-3.65 Distance protection

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit 7c53f78 | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.64
Owned paths: `contracts/studies/protection-command.schema.json`, `contracts/studies/study-result.schema.json`, `docs/contracts/proposals/cc-31-distance-protection.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `packages/py/qe_report/src/qe_report/native/**`, `packages/py/qe_report/tests/**`, `apps/web/src/power/diagram/**`, `apps/web/src/power/plant/**`, `apps/web/src/power/App.tsx`, `apps/web/src/power/store.ts`, `apps/web/src/power/theme/**`, `apps/web/tests/power/**`, `apps/web/e2e/power/protection.spec.ts`, `examples/power_v1/**`, `docs/learning/protection-and-arc-flash.md`

Approved by Peter on 31 December 2026. Second of three steps of the protection work. A relay on the drawing may measure impedance: set its zones, put a fault along a line, and see in which zone the relay sees it and when it trips.

Contract Change CC-31, additions only. A relay may hold a distance element with up to five zones, each with direction, reach in ohm on the primary side and time; line angle; residual compensation. A relay may do without the overcurrent element when it has another one.

1. Engine: voltages of all sequences at every relay. Six loops, three between phases and three to earth with residual compensation k0 = (Z0 - Z1) / (3 Z1). Mho characteristic. Direction from the voltage before the fault, so that a fault right in front of or behind the relay is told apart.
2. Zones are timers in the same run of events as the overcurrent elements, so mixed schemes work and backup is found in the same way.
3. Results: measured resistance and reactance, loop, zone and time for each fault; an R-X diagram per relay with its zones, the line and the faults, drawn with equal axes.
4. Dialog: zones can be filled from the data of the line by the rules of the Alstom guide, 80 percent and 120 percent, which the user can change. Times are always given by the user.

Limits, stated in every result: all six loops measure without phase selection; load, transformer errors, power swings and parallel-line coupling are left out.

Acceptance:

- The measured impedance of a bolted fault at x percent of a line fed from one end is x percent of the line impedance for all fault types; behind a second source it shows the infeed error by hand calculation.
- Faults at 79, 81, 119 and 121 percent fall in the right zone of a relay set to 80 and 120 percent; faults behind the relay never start a forward zone, also at zero distance.
- Two lines in a row with distance relays trip in the right order; the last 20 percent of a line in zone 2 time.
- Browser journey: a distance relay from the line data, a fault in zone 1 and one in zone 2, the R-X diagram.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record:

### WP-3.66 Directional and differential protection, damage curves

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit 97d5c8d | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.65
Owned paths: `contracts/studies/protection-command.schema.json`, `contracts/studies/study-result.schema.json`, `docs/contracts/proposals/cc-32-directional-differential.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `packages/py/qe_report/src/qe_report/native/**`, `packages/py/qe_report/tests/**`, `apps/web/src/power/diagram/**`, `apps/web/src/power/plant/**`, `apps/web/src/power/App.tsx`, `apps/web/src/power/store.ts`, `apps/web/src/power/theme/**`, `apps/web/tests/power/**`, `apps/web/e2e/power/protection.spec.ts`, `examples/power_v1/**`, `docs/learning/protection-and-arc-flash.md`

Approved by Peter on 31 December 2026. Third of three steps of the protection work.

Contract Change CC-32, additions only.

1. Directional elements: the phase and the earth element of a relay may look one way only, into the element or away from it, with a characteristic angle given by the user. Phase elements compare each phase current with the voltage between the two other phases, earth elements the residual current with the residual or the negative-sequence voltage. A dead voltage uses the value from before the fault.
2. Differential zones: a line, a transformer or a busbar with the relays at all its ends. Difference and bias current of every phase, two slopes, smallest setting and time. For a transformer the ratio and the vector group are corrected and the zero sequence is taken out. A trip opens every end. The zone works in the same run of events, so its backup is found in the same way.
3. Damage: a short-time withstand (current and seconds, given by the user) of a line or transformer as an I2t line in the time-current chart, and for every fault the heat that the element took until the fault was cleared against what it can take.
4. Drawing, dialogs, tables and reports show the same.

Limits, stated in every result: current transformer errors, inrush and charging current compensation are left out; a zone with a tap changer away from its middle position shows a real difference current.

Acceptance:

- Two parallel feeders with directional relays at the far ends trip only the faulty one, for all fault types; the same relays without direction trip both.
- Direction is right in random networks for faults in front of and behind the relay, including zero distance.
- The difference current of a healthy zone is zero for every fault outside it, for lines, busbars and transformers of every vector group in the network contract; for a fault inside it equals the fault current by hand calculation.
- The bias characteristic equals a hand calculation on both slopes and at the corner.
- The heat of a fault that is cleared in steps equals the sum of I2t worked by hand.
- Browser journey: directional relays on parallel feeders; a differential zone on a transformer with one fault inside and one outside.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record: [!] Changed design | due to healthy phases that looked like a fault in front in more than half of 1505 random earth faults behind the relay, while original was phase elements that only compare with the voltage between the two other phases, as it was better for direction to ask the negative sequence as well | Claude | 2027-01-01

### WP-3.67 A timeout test that does not depend on the speed of the machine

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit 3a72647 | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: none
Owned paths: `tests/integration/test_phase2_routing.py`, `docs/learning/worker-timeouts.md`

Approved by Peter on 1 January 2027. `test_worker_timeout_kills_and_releases_slot` gives Python 0.05 s to start and answer. On a busy machine that is not enough, and a good commit turns red.

1. Only the part that must run into the limit keeps the short limit. The part that must succeed gets a generous one.

Acceptance:

- `uv run pytest tests/integration/test_phase2_routing.py` passes 20 times in a row while every processor core is busy.
- The test still fails when the runner does not release its slot after a timeout.

Learning note: `docs/learning/worker-timeouts.md`

Change record:

### WP-3.68 Fuses and breakers from data sheet points

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit e832cfa | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.66
Owned paths: `contracts/studies/protection-command.schema.json`, `contracts/studies/study-result.schema.json`, `docs/contracts/proposals/cc-33-curves-from-points.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `packages/py/qe_report/src/qe_report/native/**`, `packages/py/qe_report/tests/**`, `apps/web/src/power/diagram/**`, `apps/web/src/power/plant/**`, `apps/web/src/power/App.tsx`, `apps/web/src/power/store.ts`, `apps/web/src/power/theme/**`, `apps/web/tests/power/**`, `apps/web/e2e/power/protection.spec.ts`, `examples/power_v1/**`, `docs/learning/protection-and-arc-flash.md`

Approved by Peter on 1 January 2027 as part of the work on protection. Half of a plant is protected by fuses and moulded case breakers. Their curves are drawings in a data sheet, not formulas.

Contract Change CC-33, additions only.

1. A phase or earth element may have a curve of points (current in A, time in s) typed from a data sheet, with straight lines between them on logarithmic scales. No device data comes with the program.
2. A device may have a second line of points for the end of clearing: melting and total clearing of a fuse, or the two edges of the band of a breaker. Then the device acts at the first line, the current stops at the second, and grading compares the slow edge of the near device with the fast edge of the far one.
3. What must not trip: load points and lines that the protection has to let pass, such as the start of a motor (current and seconds) or the inrush of a transformer. The study checks every device against the ones given for its element and shows them in the chart.
4. Dialog, chart, tables and reports show the same.

Limits, stated in every result: let-through energy of current-limiting fuses below the shortest time in the data is not known; ambient temperature and preloading are left out.

Acceptance:

- Interpolation equals a hand calculation; at a point it gives the point; below the smallest current the device does not act.
- A fuse behind a relay and a relay behind a fuse give the hand-worked margins, with the band on the right side.
- A points curve sampled from a formula curve gives the same times and the same order of tripping as the formula.
- A device that would trip during the start of a motor is named, one that lets it pass is not.
- Browser journey: type a fuse, see the band in the chart, see that it saves the cable.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record: 2027-01-01, review by ChatGPT. Between the two edges of a band a device no longer counts as cleared, its opening time is null. Currents that must pass may say their direction, their residual current and what leaves at the other side; whatever is not said stays open and the study does not report that its limits are met.

### WP-3.69 A complete protection scheme, worked step by step

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit 7e52bdf | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.68, WP-3.70
Owned paths: `examples/power_protected/**`, `packages/py/qe_power/tests/native/protection/test_worked_example.py`, `docs/learning/protection-worked-example.md`

Approved by Peter on 1 January 2027 as part of the work on protection. An example project that opens in the program, and the reasons behind every setting in it.

1. The plant of `examples/power_v1` with protection for every element: differential zones on transformers, cables and the main boards, time-graded backup, directional relays at the far ends, a fuse and a relay at T3, thermal limits, and currents that must pass.
2. A learning note that derives each setting by hand, shows a first design that fails and why, and names what the scheme still cannot do.
3. The start of the pump motor comes from the motor starting study, with one cable out and with T1 out, and passes every relay on its way.

Acceptance:

- A table written by hand, not taken from the program, says for each of 17 places and four fault types which devices open first. The program agrees at the highest and lowest fault level, and with T1 out of service.
- The needed margin holds behind them, and every element with a thermal limit also survives when any one of the first devices fails. Exceptions are listed one by one in the test and in the note.
- Every number in the note that the program can calculate is checked by the test.
- The failures that the note describes happen in the program as well.

Learning note: `docs/learning/protection-worked-example.md`

Change record: 2027-01-01, review by ChatGPT of PR 130: start current from the motor study, expected devices by hand, heat with failed first devices.

### WP-3.70 Heat when the first devices fail

Status: [x] Done | implemented by Claude (claude-opus-5-6) | commit 6b49e7d | 2027-01-01
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.68
Owned paths: `contracts/studies/protection-command.schema.json`, `docs/contracts/proposals/cc-34-heat-with-backup.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `apps/web/src/power/plant/**`, `apps/web/tests/power/**`, `docs/learning/protection-and-arc-flash.md`

Found by ChatGPT in the review of PR 130: a small transformer survives a fault at its low voltage side only as long as its fuse works. The study calculates the heat that the backup lets through and judges nothing about it.

Contract Change CC-34, an addition only.

1. A thermal limit may ask that the element also survives when any one of the devices that open first fails. Then that heat is judged like the other one, and an element that nothing protects any more is a violation too.
2. Without that wish the study still says in its messages which element would not survive.
3. Dialog, table and report show both answers apart.

Acceptance:

- Heat with a failed first relay equals a hand calculation: current squared times the time of the backup.
- An element that survives only with its first device is named, and is a violation when the command asks for it.
- A fault that nothing clears after the first failure is reported as not survived, never as a heat of zero.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record:

### WP-3.71 A relay that opens another breaker

Status: [ ] Not started
Lane: Product owner (Claude), reviewed by ChatGPT and Codex
Depends on: WP-3.69, WP-3.70
Owned paths: `contracts/studies/protection-command.schema.json`, `docs/contracts/proposals/cc-35-relay-opens-another-breaker.md`, `packages/ts/contracts/**`, `packages/py/qe_core/src/qe_core/studies/**`, `packages/py/qe_core/tests/**`, `packages/py/qe_power/src/qe_power/native/protection/**`, `packages/py/qe_power/tests/native/protection/**`, `apps/web/src/power/plant/**`, `apps/web/src/power/diagram/**`, `apps/web/tests/power/**`, `apps/web/e2e/power/protection.spec.ts`, `examples/power_protected/**`, `docs/learning/protection-and-arc-flash.md`, `docs/learning/protection-worked-example.md`

Approved by Peter on 1 January 2027 as part of the work on protection. The worked example shows the gap: an earth fault at a main board has no backup, because the earth current comes from the earthing transformer at the board and no incomer sees it. A real plant has a relay in the neutral of the earthing transformer that trips the incomer.

Contract Change CC-35, an addition only.

1. A relay may open breakers other than the one where it measures, one or several.
2. An earth element may measure the residual current of an earthing transformer. Such a relay has no breaker of its own and has to name what it opens.
3. The order of tripping, the nearest devices, the heat and the messages use the breakers that really open.
4. The drawing and the dialog let you place such a relay and choose what it opens.
5. The worked example gets these relays, and its known gap closes.

Acceptance:

- The relay in the neutral measures three times the zero-sequence current of the earthing transformer, by hand from the impedances.
- After its trip the chosen breaker is open, and the currents equal those of the network without that branch.
- A relay that opens its own breaker by name gives the same answer as one that does not say it.
- In the worked example every one of the 68 and 60 faults is cleared with any one first device failed.
- Browser journey: place a relay at an earthing transformer, choose the incomer, see it clear the fault when the zone is gone.

Learning note: `docs/learning/protection-and-arc-flash.md`

Change record:

## 12. Carried over from plan v1

Kept so their branches stay valid. Parked until Peter reopens them.

### WP-2.5 Solar PV first end-to-end yield slice

Status: [ ] Not started
Lane: B, parked (branch `wp-2.5-pv-yield`); full text in `docs/plan/PLAN-v1.md`
Depends on: WP-2.4 (Done, see archive)
Owned paths: `packages/py/qe_pv/**`, `packages/py/qe_api/src/qe_api/pv/**`, `packages/py/qe_cli/src/qe_cli/pv/**`, `packages/py/qe_report/src/qe_report/pv/**`, `packages/py/qe_report/tests/pv/**`, `apps/web/src/workspaces/pv/**`, `apps/web/tests/pv/**`, `apps/web/e2e/pv/**`, `tests/fixtures/pv/**`, `tests/integration/pv/**`, `examples/pv/**`

Learning note: `docs/learning/pv-first-yield-study.md`, explaining solar geometry, POA, temperature, loss order, clipping and energy coverage.
Change record: none

### WP-2.6 Industrial automation first end-to-end scan slice

Status: [x] Done | implemented by ChatGPT and Claude | commit 1bd5bee | 2026-12-30
Lane: A, parked; full text in `docs/plan/PLAN-v1.md`
Depends on: WP-2.4, WP-2.9 (Done, see archive)
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_api/src/qe_api/plc/**`, `packages/py/qe_cli/src/qe_cli/plc/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_report/tests/plc/**`, `apps/web/src/workspaces/plc/**`, `apps/web/tests/plc/**`, `apps/web/e2e/plc/**`, `tests/fixtures/plc/**`, `tests/integration/plc/**`, `examples/plc/**`

Learning note: `docs/learning/plc-first-scan-and-process-study.md`, explaining ST evaluation, scan images, timer/counter state and discrete interlocks.
Change record: none

### WP-2.30 Power research refresh against the original products

Status: [ ] Not started
Lane: B (ChatGPT), optional; draft prepared, full text in `docs/plan/PLAN-v1.md`
Depends on: WP-2.12 (Done, see archive)
Owned paths: `docs/research/power/refresh-2026-10.md`

Learning note: none.
Change record: none

---

## 13. Planning for later phases

### WP-5.90 Phase 5 plan: industrial automation and concentrator

Status: [x] Done | implemented by ChatGPT and Claude | commit eb04adb | 2026-12-30
Lane: PO (Claude), first draft by ChatGPT
Depends on: none
Owned paths: `docs/plan/PHASE-5-AUTOMATION.md`, `docs/plan/PHASE-5-CONCENTRATOR.md`

Authorized by Peter on 2026-12-30: deliver the reworked Phase 5 proposal from a branch of this WP, replacing PR #92, so that the ownership check passes. This WP covers the two planning documents only. It authorizes no implementation, contract change or queue entry: the Phase 5 WPs become buildable only when Peter approves them into this file.

Acceptance: every CI check passes on the PR head, including the ownership check; every dependency in the plan comes earlier in its build order; Peter merges.

Learning note: none.
Change record: none

### WP-6.90 Phase 6 plan: circuits and control

Status: [x] Done | implemented by Claude | commit 53b989d | 2026-12-31
Lane: PO (Claude)
Depends on: none
Owned paths: `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`

Authorized by Peter on 2026-12-31: deliver the Phase 6 proposal from a branch of this WP, as WP-5.90 did for Phase 5, with the part that can be built independently while Phases 3 and 4 are confirmed. This WP covers the planning document only. It authorizes no implementation, contract change or queue entry: the Phase 6 WPs become buildable only when Peter approves them into this file.

Acceptance: every CI check passes on the PR head, including the ownership check; every dependency in the plan comes earlier in its build order; Peter merges.

Learning note: none.
Change record: none

---

## 14. Milestone M5.0: Automation foundation

Authorized by Peter on 2026-12-30: start Phase 5 isolated from Phase 4, then integrate when Phase 4 is ready. Claude builds, Peter approves contract changes and merges. Requirements and reasons are in `docs/plan/PHASE-5-AUTOMATION.md`; this section makes the first milestone buildable. Later milestones are added here one at a time.

**Isolation rule.** Phase 4 (PR #94) works in the shared API jobs, the workbench shell and the web entry pages. Until it is merged, a Phase 5 WP changes none of these: `packages/py/qe_api/**`, `packages/py/qe_core/src/qe_core/results/**`, `apps/web/**`, `examples/solar*/**`, `contracts/pv/**`, `packages/py/qe_pv/**`. WP-5.00 to WP-5.02 stay outside them. WP-5.03 and WP-5.04 are the integration step and start only after that merge.

**Integration check.** Before each Phase 5 merge, the branch is merged with the current Phase 4 branch in a scratch worktree and the PLC tests run there. The result goes in the PR.

### WP-5.00 Automation baseline and research refresh

Status: [x] Done | implemented by Claude | commit d16d56e | 2026-12-30
Lane: E and V (Claude)
Depends on: WP-2.6, WP-2.28 (Done, see archive), WP-5.90
Owned paths: `tests/benchmarks/automation/**`, `docs/benchmarks/automation-baseline-2026-12.md`, `docs/research/automation/capability-register.md`, `docs/specs/structured-text-subset.md`, `docs/plan/PHASE-5-AUTOMATION.md`

1. Freeze the behaviour of `quantic-st-0.1`: authored programs that use every operator, type, statement and block and raise every diagnostic code, with their complete traces stored in the repository. Label them as a freeze against change, not as proof of correctness, and name the handwritten tables that are the proof.
2. Record the baseline: revision, versions, input hashes and the result of every legacy PLC test group (contracts, parser, blocks, scan, plant, event preview, CLI, API, report, browser), with passed, failed, skipped and not run kept apart.
3. Write the capability register: every finding AF1 to AF12 and gap AG1 to AG9 with its status (supported, limited, missing, deferred), its evidence and the WP that closes it, with the rights of each source.
4. Add the limits of WP-2.6 to the language specification.
5. Refresh section 1 of the Phase 5 plan against main and write down the isolation from Phase 4.

Acceptance:

- `uv run pytest tests/benchmarks/automation` passes; a changed trace, a removed case or a missing diagnostic code fails it.
- Every operator, type, block and diagnostic code of the parser, scanner and blocks is covered, checked by a test that reads them from the code.
- The register names all 21 items, each with a status and an owner WP.
- No product code changes.

Learning note: none.
Change record: none

### WP-5.01 Contract Change CC-22: automation model v1

Status: [x] Done | implemented by Claude | commit 7c34155 | 2026-12-30
Lane: D (Claude), runs alone on `contracts/automation/`
Depends on: WP-5.00
Owned paths: `contracts/automation/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/ts/contracts/**`, `tests/integration/automation/**`, `docs/contracts/automation-v1.md`, `docs/contracts/proposals/cc-22-automation-v1.md`

Versioned contracts for project, controller, resource, task, program organisation unit, tag, instance, I/O and diagram, with stable IDs, typed units and named capability profiles. The CC-6 files stay readable and unchanged. Peter approved the build on 2026-12-30 ("build to 5.07, ask when you need clarity"); the proposal document records every choice for his review.

Acceptance:

- A CC-6 model migrates on a copy and gives the frozen traces of WP-5.00; the original bytes are unchanged.
- Duplicate IDs, missing links and unsupported major versions are refused with the element and field.
- Python and TypeScript bindings are generated and checked in CI; every existing contract test passes.

Learning note: `docs/learning/automation-project-model.md`, explaining controller, resource, task, program and I/O, and why each has its own identity.
Change record: none

### WP-5.02 Typed intermediate representation for PLC programs

Status: [x] Done | implemented by Claude | commit a174ca1 | 2026-12-30
Lane: E (Claude)
Depends on: WP-5.01
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `tests/integration/automation/**`, `docs/specs/automation-ir.md`

Lexer, syntax tree and type checker that produce a versioned intermediate representation with source spans, stable node IDs and a declared execution order, so that ST, LD, FBD and SFC share one engine. The old parser and its results stay as they are.

Acceptance:

- Every program frozen in WP-5.00 gives the same trace through the new representation as through the old engine.
- The same program always gives the same representation; every node maps back to its source position.
- Name collisions, wrong types and unsupported features stop at build time with line and column; an unknown instruction is never skipped.

Learning note: `docs/learning/plc-intermediate-representation.md`, explaining how four languages become one program.
Change record: none

### WP-5.03 Automation studies in the shared job system

Status: [x] Done | implemented by Claude | commit 6327ead | 2026-12-31
Lane: D (Claude), integration with Phase 4
Depends on: WP-5.01, WP-5.02, WP-5.07, the merge of the Phase 4 workbench (PR #102 and #103, which replaced #94)
Owned paths: `packages/py/qe_api/**`, `packages/py/qe_cli/**`, `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/__init__.py`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_report/tests/plc/**`, `tests/integration/plc/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`

Automation runs through the merged `/api/v1` jobs and result store, with explicit dispatch by domain, an immutable snapshot, bounded trace pages, cancellation and replay.

Acceptance:

- An unknown command and a stale revision are refused before any engine runs; a cancelled run never looks successful.
- Every power and solar v1 test passes unchanged.
- The same run through CLI and API gives the same result and input hash.
- Review by ChatGPT (`@codex review`): no open P0 or P1 finding on the head commit.

Learning note: none.
Change record: none

### WP-5.04 Automation workspace in the workbench

Status: [x] Done | implemented by Claude | commit aa6975b | 2026-12-31
Lane: U (Claude), integration with Phase 4
Depends on: WP-5.02, WP-5.03
Owned paths: `apps/web/**`, `examples/automation/**`, `packages/py/qe_api/**`, `docs/api/v1.md`

The automation workspace inside the merged workbench shell: controller, tag and task editors, typed validation, save, open and undo. Every dialog also has a JSON tab.

Acceptance:

- A browser journey builds a minimal program from fields, runs the legacy example, follows an error to its source and keeps unsaved changes while moving around.
- Every power and solar journey passes unchanged; the old PLC page keeps working until WP-5.10.
- Review by ChatGPT (`@codex review`): no open P0 or P1 finding on the head commit.

Learning note: none.
Change record: none

---

## 15. Milestone M5.1: PLC programming, engine part

Authorized by Peter on 2026-12-30: build to WP-5.07. These three packages need nothing from Phase 4; the isolation rule of section 14 applied until the integration step, which is Done. The rest of M5.1 is added one package at a time: WP-5.08 and WP-5.09 on 2026-12-31 with Peter's yes; the ladder editor and the motor starter follow.

### WP-5.05 Structured Text types and expressions

Status: [x] Done | implemented by Claude | commit 0507153 | 2026-12-30
Lane: E (Claude)
Depends on: WP-5.02
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `tests/integration/automation/**`, `docs/specs/structured-text-1.0.md`, `docs/specs/automation-ir.md`

The named subset `quantic-st-1.0`: all integer, real, bit string and text types with their exact ranges, enumerations, arrays, structures and aliases, typed and based literals, implicit widening only where no value can change, and explicit conversions.

Acceptance:

- Numeric ranges, rounding and bit operations agree with an independent oracle over every type.
- Overflow, a value outside a conversion target, an index outside its bounds and a division by zero stop the run with line and column; nothing wraps silently.
- Time arithmetic is exact in whole milliseconds. Unsupported syntax fails at build time.

Learning note: `docs/learning/plc-data-types.md`, explaining ranges, two's complement, rounding and why nothing wraps silently.
Change record: none

### WP-5.06 Functions, function blocks and control statements

Status: [x] Done | implemented by Claude | commit edac726 | 2026-12-30
Lane: E (Claude)
Depends on: WP-5.05
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `tests/integration/automation/**`, `docs/specs/structured-text-1.0.md`, `docs/specs/automation-ir.md`

User functions and function blocks with input, output, in-out, local, temporary and constant variables; named and positional calls; IF, CASE, FOR, WHILE, REPEAT, EXIT, CONTINUE and RETURN.

Acceptance:

- Two instances of a block never share state; parameter modes, aliasing, return values and scope are each tested against answers worked by hand.
- Recursion is refused at build time. A loop that does not end stops at the execution budget with its line and column.
- The worked examples of the owned PLC books that use these statements give the printed behaviour.

Learning note: `docs/learning/plc-functions-and-blocks.md`, explaining state, instances, parameter modes and the scan budget.
Change record: none

### WP-5.07 Versioned instruction library

Status: [x] Done | implemented by Claude | commit 13a8ab4 | 2026-12-30
Lane: E (Claude)
Depends on: WP-5.06
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `tests/integration/automation/**`, `docs/specs/instruction-library-1.0.md`, `docs/specs/structured-text-1.0.md`, `docs/specs/automation-ir.md`, `docs/research/automation/capability-register.md`

Library `quantic-iec-1.0`: edge detection, bistables, timers, counters, comparison, selection, mathematics, bit and text functions, each with its rule, source and corner cases. An omitted block input keeps its previous value.

Acceptance:

- Zero and changed preset, omitted arguments, conditional and repeated calls, simultaneous reset, load and edge, and saturation are worked by hand for every block.
- Each rule names its source or is marked as our choice. No equivalence with a vendor is claimed.
- The register of WP-5.00 is updated for AF5 to AF8 and AG8.

Learning note: `docs/learning/plc-instruction-library.md`, explaining edges, timers, counters and what happens when a call is skipped.
Change record: none

### WP-5.08 Controller runtime for one task

Status: [x] Done | implemented by Claude | commit f750733 | 2026-12-31
Lane: E and U (Claude, lane B)
Depends on: WP-5.03, WP-5.04, WP-5.07
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`, `docs/specs/controller-runtime.md`, `docs/research/automation/capability-register.md`

All programs of one cyclic task run together, in their order, over shared tags. A second kind of study, `controller`, runs a task; the kind `scan` for one program stays as it is. Several tasks with their own periods and priorities are WP-5.11, watchdog and missed deadlines WP-5.12, restart and retained values WP-5.13.

1. One cycle has fixed parts: sample the outside, run each program (read tags, execute, write tags), commit to the outside, move the processes. The specification names the source of each rule or marks it as our choice.
2. Fault model: a fault stops the controller in that cycle; the outside keeps what was committed before, and the result names the program, the line, the programs that had finished and the working.
3. Checkpoint: the complete state between two cycles as JSON, from which another runtime continues with identical results. A damaged or foreign checkpoint is refused.
4. Diagnostics of the runtime: statements per program and cycle against the limit, several writers of one tag, events that nothing can see.
5. The study runs through the existing jobs, result store, replay, command line, report and screens. The work of a run is limited over all its programs.

Acceptance:

- A task with one program gives the scans of the kind `scan`; the motor starter gives the scans of the frozen CC-6 engine.
- Events before, at and between boundaries, dependent assignments across programs, the order of programs and two writers of one tag are worked by hand.
- A run that is stopped at any cycle and continued from its checkpoint equals the run without a stop, with timers, counters, edges, arrays and nested blocks.
- A fault leaves nothing of its cycle outside; a stored run calculates again to the same values.
- A browser journey runs two programs that share tags, follows a value from one program to the other and a fault to its line.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/plc-controller-runtime.md`, explaining the scan cycle, the process image, the order of programs and why a value can arrive one cycle late.
Change record: none

### WP-5.09 Structured Text editor and debugger

Status: [x] Done | implemented by Claude | commit b19a843 | 2026-12-31
Lane: E and U (Claude, lane B)
Depends on: WP-5.04, WP-5.08
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `apps/web/src/power/automation/**`, `apps/web/src/power/api.ts`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/plc-debugger.md`, `docs/specs/controller-runtime.md`, `docs/research/automation/capability-register.md`

The program text gets the help of an editor, and a study can be walked through statement by statement. A debug session is a view of the same deterministic run as the study: it stores nothing in the project and gives no result.

1. Editor: words of the language, comments, texts and numbers are marked without relying on colour alone; a problem is underlined at its place; completion offers the variables, fields, block inputs and outputs, functions, enumeration values and words that are valid for the program.
2. Position: a session stands between two scans or before one statement. Every answer is calculated from the checkpoint of the scan and the number of the statement, so waiting changes nothing and the same commands give the same answers.
3. Commands: step into, over and out, to the next scan, continue to a breakpoint or the end, and back to an earlier position. The work of one answer is limited; a long way is walked in parts and can be paused.
4. Breakpoints belong to lines of a program unit and move with the text. A line without a statement leads to the next one and says so.
5. Values: the variables where the program stands, the calls that led there, a watch window with names chosen by the user, the values of this scan beside their lines, and a timeline of the watched values.
6. Overrides: a tag, an open input or the overload relay of a motor starter can be held at a value. It acts from the next scan, is shown in a banner as long as it acts, and is never written into the project, the study or a stored run.

Acceptance:

- Walked to its end, by statements, by scans or by continue, a session gives the tag values of the stored run of the same study, for one program and for a task.
- Hand cases: into, over and out of functions and nested blocks; order of programs; loops; several statements on one line; a fault with its line.
- An override changes nothing before the next scan and no other value by itself; after its release the run goes on from the values outside.
- Damaged positions, unknown names, wrong types and endless loops give a diagnostic, never an exception or an endless answer.
- A browser journey completes a name, sets a breakpoint, stops there, steps through two programs, watches a value, overrides an input, releases it and corrects a line, after which the session says that it is old.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/plc-debugging.md`, explaining breakpoints, stepping, why time stands still between two statements, and what forcing does to a real plant.
Change record: none

### WP-5.11 Several tasks on one controller

Status: [x] Done | implemented by Claude | commit e2540c5 | 2026-12-31
Lane: E and U (Claude, lane B)
Depends on: WP-5.08, WP-5.09
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`, `docs/specs/controller-tasks.md`, `docs/specs/controller-runtime.md`, `docs/research/automation/capability-register.md`

A third kind of study, `resource`, runs all tasks of one controller CPU: cyclic and event tasks with their priorities, over shared tags. No contract changes: tasks, priorities and triggers are in CC-22 already. The execution time of a task is an assumption that the user enters in the study; no time of a real controller is claimed. Budget, watchdog and an event queue are WP-5.12.

1. Schedule: one CPU, the more urgent task first and able to interrupt, the longest waiting one first among equals, project order as the last tie-break. Each rule names its source or is marked as our choice.
2. Execution time: a fixed part per run and a part per statement, whole nanoseconds inside, zero allowed for a purely logical schedule.
3. Data: a task works on its own copy of the tags from its start and gives its outputs when it ends. Where a real controller could change a value in the middle of an interrupted task, the result says so.
4. Event tasks start at the rising edge of their trigger tag, from outside or from another task. A chain of events that never lets time go on stops the run with a diagnostic.
5. Result: every release with its start, interruptions and end, response times, skipped releases, load of the CPU, and signals at the times when tasks give them. Report, API, command line and screens show it.

Acceptance:

- A CPU with one cyclic task and no execution time gives the values of the kind `controller`, scan by scan, timers and motor starter included.
- Schedules of two and three tasks, with interruption, equal priority, simultaneous release, a skipped release and an event inside a run, agree with tables worked by hand, and random task sets agree with an independent simulation in steps of time.
- The worst response time of a set of cyclic tasks agrees with the published response-time equation.
- Hand cases for shared values: written before, during and after a run of another task; two writers in two tasks; feedback of a motor starter read by another task.
- A fault, an event loop, too many runs and an unsupported model give a diagnostic; a stored run calculates again to the same values.
- A browser journey runs two tasks, reads their schedule, changes a priority and sees the other order.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/plc-tasks-and-priorities.md`, explaining tasks, priority, interruption, response time, load and why shared values need care.
Change record: none

### WP-5.12 Execution limits: deadlines, budget, watchdog and event queue

Status: [x] Done | implemented by Claude | commit 0eba589 | 2027-01-01
Lane: E and U (Claude, lane B)
Depends on: WP-5.11
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`, `docs/specs/controller-limits.md`, `docs/specs/controller-tasks.md`, `docs/research/automation/capability-register.md`

A study of all tasks can also watch them: does each run end in time, does it need more time than allowed, does a watchdog stop the controller, are events lost. No contract changes: the watchdog time is in CC-22, everything else belongs to the study. A study without limits keeps its meaning and its results. All times are simulated from assumed execution times. This is no guarantee about a real controller and no safety function.

1. Deadline of a run, counted from its release: the period of a cyclic task unless the study gives another one; for an event task only when the study gives one. Missed ones are counted and the first is named.
2. Budget: the most time on the CPU that one run may need, interruptions not included. Exceeding it is reported and changes nothing in the schedule.
3. Watchdog of the model: a run that has not ended when its watchdog time is over, counted from its start with interruptions, stops the controller at that moment. Nothing of the run counts.
4. Event queue: an event task can keep a stated number of releases that come while it still runs. A release that finds the queue full is lost and counted.
5. Messages come in the order of time. The envelope says whether a limit was violated. Report, API, command line and screens show limits, margins and the first violation.

Acceptance:

- Hand schedules: a missed deadline and the return to normal after it; a budget exceeded by a loop; a watchdog that expires in the run, during an interruption, at the same moment as the end of the run (no fault) and before a fault of the program; a queue that fills, overflows and empties; simultaneous releases into a queue.
- Random task sets with queues and watchdogs agree with an independent simulation in steps of time.
- Without limits, results are the same as those of WP-5.11, value by value.
- Messages of one run have one order, whatever the order of the tasks in the limits of the study.
- A run can be cancelled and leaves no result; the next run is not disturbed.
- A browser journey sets a watchdog, sees the controller stop and its place in the schedule, and sees events lost and then kept with a longer queue.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/plc-deadlines-and-watchdog.md`, explaining deadline, margin, budget and watchdog, why the watchdog is no safety function, and what a queue can and cannot repair.
Change record: none

### WP-5.13 Restart and retained values

Status: [x] Done | implemented by Claude | commit 4041c1f | 2027-01-01
Lane: E and U (Claude, lane B)
Depends on: WP-5.11, WP-5.12
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`, `docs/specs/controller-restart.md`, `docs/specs/controller-limits.md`, `docs/specs/controller-tasks.md`, `docs/specs/controller-runtime.md`, `docs/research/automation/capability-register.md`

A study of all tasks can switch the controller off and on again. A warm restart keeps the values that are marked `retain`, a cold restart keeps nothing. No contract changes: `retain` of tags and variables is in CC-22 already, restarts and kept values belong to the study. A study without restarts keeps its meaning and its results. Whether a real controller keeps a value also depends on its battery and its settings; nothing is claimed about one.

1. Restart in a study: time, warm or cold, and how long the controller is off. Off means that no task runs, runs that had not ended are gone, and the contactors open. The world outside goes on.
2. What is kept, per running program and tag: variables marked `retain` with everything inside them, such as a timer or a function block, as of the last completed run of their task. Everything else starts again with its start value.
3. A controller that stopped by a fault or a watchdog goes on at its next restart. The result names each stop and each restart with its kind.
4. The kept values of a run as a document with a version. Another study can begin with it as a warm start. A changed program takes what still fits, by name and type, and the result names what was new, gone or of another type. A damaged document, or one of an unknown version, is refused.
5. Report, API, command line and screens show restarts, the time off, kept values and what did not fit.

Acceptance:

- Hand cases, warm and cold: a counter, a timer, an edge, a nested function block, an array, a structure, inputs and outputs, and tags with and without `retain`; two running copies of one program keep their own values.
- Switched off in the middle of a run, at its end, with waiting tasks and queued events, during an event from outside, twice in a row, and after a fault and a watchdog.
- A motor does not start by itself after a warm restart unless the program says so; a case where it does is shown and named.
- A run that begins with the kept values of another run goes on like the restarted run would. A stored run calculates again to the same values.
- Changed programs: a new, a removed and a renamed variable, another type, another function block, a structure with a new field. Damaged documents never raise an exception.
- Without restarts, results are the same as before, value by value.
- A browser journey marks a variable, sees its value after a warm and a cold restart, and starts another study with the kept values.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/plc-restart-and-retain.md`, explaining memory of a controller, warm and cold restart, what to retain and what never to retain, and why a machine must not start by itself.
Change record: none

### WP-5.49 Contract Change CC-25: ladder programs and analog channels

Status: [x] Done | implemented by Claude | commit 8e133f7 | 2027-01-01
Lane: D (Claude, lane B), runs alone on `contracts/automation/`
Depends on: WP-5.13
Owned paths: `contracts/automation/project.schema.json`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_plc/src/qe_plc/st/project.py`, `packages/py/qe_plc/src/qe_plc/run.py`, `packages/py/qe_plc/tests/test_ladder_contract.py`, `packages/ts/contracts/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `tests/integration/automation/**`, `docs/contracts/automation-v1.md`, `docs/contracts/proposals/cc-25-ladder-and-analog-channels.md`

Peter approved this change on 2027-01-01. Two optional additions to `automation/project`: a program body can be ladder rungs, and an analog channel can say how its raw number becomes a value. Nothing is removed or renamed. This package defines and checks the form. Running rungs is WP-5.16, calculating channels is WP-5.14; until then a project with these parts can be stored and is refused with a clear message when it should run what nobody can run yet.

1. Body with `language: ld`: rungs with a condition of series, parallel, contacts, comparisons and blocks, and outputs of coils and calculations. Operands and values are short Structured Text expressions. The order of the lists is the order of execution, and no positions are stored.
2. Analog channel: `scaling`, `limits`, `filter_ms`, `deadband`, `stale_after_ms`, `quality_tag_id`. No default thresholds.
3. Version 1.1.0 is needed exactly when one of the new parts is used. A document of version 1.0.0 is valid as before; one with a new part and the old version is refused.
4. Python checks for what a schema cannot say: identities, sizes, order of limits, units, types of tags. TypeScript bindings are generated.

Acceptance:

- Every stored example and every test project of version 1.0.0 stays valid and gives the same input hash and results.
- The two examples of the proposal are valid. Each rule has a case that breaks it and is refused with the element and field.
- A reader that knows only 1.0.0 refuses 1.1.0 by its version. Damaged documents never raise an exception.
- The web pages show a ladder program that they cannot edit yet without an error and without changing it.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/automation-project-model.md` stays valid; the additions are explained in `docs/contracts/automation-v1.md`.
Change record: none

### WP-5.16 Ladder diagram editor

Status: [x] Done | implemented by Claude | commit 2e7ede3 | 2027-01-01
Lane: E and U (Claude, lane B)
Depends on: WP-5.49, WP-5.07, WP-5.09
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `tests/benchmarks/automation/**`, `docs/api/v1.md`, `docs/contracts/automation-v1.md`, `docs/specs/plc-ladder.md`, `docs/specs/plc-debugger.md`, `docs/specs/structured-text-1.0.md`, `docs/research/automation/capability-register.md`

Programs, function blocks and functions can be drawn as ladder rungs, in the form of CC-25. Rungs are compiled to the same tree as Structured Text, so types, messages, blocks, studies, the debugger and restarts are the same for both languages and both can stand in one project. No contract changes: the capability profile keeps naming the text language, and the specification names which profile also takes rungs.

1. Compiler from rungs to the native program: contacts, comparisons, series, parallel, blocks with named instances, four kinds of coils and calculations. Strict order: rungs from top to bottom, a rung from left to right, branches from top to bottom, outputs after the condition. Every message names the rung and the element.
2. Duplicate outputs: a target of a normal or negated coil that another coil or calculation of the program also writes is a warning that names both places. The last one wins. A set and a reset coil belong together and give no warning.
3. Editor with rows for rungs and no free positions: add, delete, move and copy rungs; add contacts, comparisons, blocks and coils at the selected place; put a branch around the selection; comments; names offered from the declared variables. All of it with the keyboard too. Undo as everywhere else. A rung that is not complete can be stored, and the check names what is missing.
4. Power flow in the debugger: the elements that carry power at the position, with the values of their operands. Breakpoints stand on rungs, steps go from element to element.
5. An example project with the same program in both languages, the report, the API and the command line.

Acceptance:

- Truth tables worked by hand for every element and for series, parallel, nested parallel and empty series; all combinations of the inputs run.
- Seal-in, feedback through a coil of an earlier and of a later rung, one scan delay by order, edge blocks, timers and counters in a branch, two blocks in parallel branches, a block whose output an earlier branch reads.
- Random rungs give the same as an independent evaluation written in the test, which does not use the compiler.
- Duplicate outputs, and every wrong operand, target, block, port and argument, are named with rung and element. Damaged projects never raise an exception.
- The same program in ladder and Structured Text gives equal signals for a motor starter, a tank and a timer sequence. Lossless conversion between the languages is not offered and not claimed.
- Projects without ladder programs give the same results as before, value by value.
- A browser journey builds the motor starter in ladder from an empty project with the keyboard, runs it, and sees the power flow in the debugger.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/ladder-diagrams.md`, explaining where the picture comes from, series and parallel as AND and OR, the order of execution, seal-in, why one coil should be written once, and how a rung becomes statements.
Change record: none

### WP-5.10 Motor starter from an empty project, in both languages

Status: [x] Done | implemented by Claude | commit dd99c27 | 2027-01-02
Lane: E and U (Claude, lane B)
Depends on: WP-5.09, WP-5.16
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_report/tests/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `packages/py/qe_cli/src/qe_cli/automation/**`, `apps/web/src/power/automation/**`, `apps/web/src/power/api.ts`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `apps/web/src/workspaces/plc/**`, `apps/web/src/workspaces/SuitePanel.tsx`, `apps/web/src/App.tsx`, `apps/web/src/power/App.tsx`, `apps/web/tests/plc/**`, `apps/web/tests/suite/**`, `apps/web/e2e/plc/**`, `apps/web/e2e/start.spec.ts`, `apps/web/e2e/workspace.spec.ts`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/automation-studies.md`, `docs/research/automation/capability-register.md`

The first usable delivery of Phase 5 (milestone M5.1): a virtual motor starter written once in ladder and once in Structured Text, started, stopped, tripped, reset and restarted, and proven against a sequence that was written down before the run. The PLC page of the first workspace goes, because the new pages do everything that it did.

1. Example project with two equal motor starters, one for each language: start, stop, latch, overload, reset, feedback watch and lamps.
2. Commissioning trace: a table with one row for each moment at which something changed and one column for each signal. API, command line and the result page export it as CSV.
3. Expected sequence: a table in the same form, with the columns that matter, written before the run. The command line compares a run with it, names the first difference of each signal and ends with an error when there is one.
4. The old PLC page is removed. A project of the first workspace shows where its PLC program goes now: the import that exists since WP-5.04. Its command line, its contracts and its stored results stay.

Acceptance:

- The expected sequence of the example is worked by hand from the circuit and the scan rules, and both programs meet it: normal start and stop, start while tripped, trip while running, reset with and without a pressed start button, stop and start at the same moment, and a power failure of the controller with a warm and a cold restart.
- Both programs give the same signals at every time, also for random button presses over thousands of scans.
- The exported table is the same from the API, the command line and the page. A changed value, a missing signal, a wrong number of columns, a time that does not exist and a file that is no table are named, and never raise an exception.
- A browser journey builds the starter in both languages from an empty project without JSON, runs the sequence, exports the trace, saves, opens the project again and finds program, study and result unchanged.
- Everything that the old page could do is done by the new pages, item by item in the pull request. No link leads to a page that is gone.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/commissioning-a-motor-starter.md`, explaining the circuit, the sequence to test before anybody trusts a program, why it is written first, and what a simulation cannot prove about a real starter.
Change record: Status: [!] Changed design | due to the old PLC page also drawing the controller and its field devices on a canvas, while original was that the new pages do everything that it did, as it was better for showing the same links in tables now and leaving a drawing to the shared canvas of WP-5.39 | Claude | 2027-01-01

### WP-5.14 Analog channels with scaling and quality

Status: [ ] Not started
Lane: E and U (Claude, lane B)
Depends on: WP-5.49, WP-5.08, WP-5.16
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/**`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_report/tests/plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/contracts/automation-v1.md`, `docs/specs/controller-channels.md`, `docs/specs/automation-studies.md`, `docs/research/automation/capability-register.md`

A study can give a raw number to an analog input, as the card of a controller sees it, and the program gets a value in engineering units with a statement about its quality. The parts of a channel are those of CC-25. Nothing has a default threshold: what the user does not enter is not checked, and the page says so.

1. Input channel in a study of a task or of all tasks: raw value, straight line through the two points of the user, limits with a stated answer, first order filter, deadband, time without a new value, quality tag. One stated order of these steps and one exact formula for the filter, so a result does not depend on how often it is looked at.
2. Events for a channel: a new raw value, a value in engineering units that is turned into a raw one, and "no new values arrive" for a broken connection.
3. Output channel with scaling: the raw number that leaves the card.
4. Result: raw value and quality with the reason beside the signals, and for each channel how long it was bad, since when, and when its last value arrived. Report and page show them. A study of one program alone sets its tags itself and says that the channels take no part.
5. Forms for modules and channels, and an example with a level transmitter, a broken wire and a program that reacts to bad quality.

Acceptance:

- Hand cases: both end points, middle, a falling line, a value outside the two points without limits, limits exactly met and just passed, each of the four answers, a filter after one and two time constants, a deadband just below and at its size, stale to the millisecond, recovery after each kind of failure, no value yet, an integer channel without scaling.
- The filter gives the same value for any scan period and any number of looks between two events, against the closed formula.
- Two programs, several tasks, interrupted tasks, a restart, a checkpoint in the middle of a filter, and the debugger with a held tag see the same values as the study.
- A tag with two sources, an event on a tag that a channel writes, a raw value that does not fit and a channel event without a channel are refused by name. Damaged documents never raise an exception.
- Projects without these parts give the same results as before, value by value.
- A browser journey makes a module with a channel, scales it, breaks the wire in a study and sees the quality tag stop the pump.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/analog-signals-and-quality.md`, explaining raw numbers, two point scaling, live zero, filters and what they cost, deadband, stale values, and what a program should do with a bad value.
Change record: none

### WP-5.41 Control library: PID and ratio

Status: [ ] Not started
Lane: E and U (Claude, lane B)
Depends on: WP-5.07, WP-5.11, WP-5.14
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_api/src/qe_api/v1/automation.py`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `apps/web/src/power/automation/**`, `apps/web/src/power/api.ts`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/api/v1.md`, `docs/specs/control-library-1.0.md`, `docs/research/automation/capability-register.md`

Two function blocks, `PID` and `RATIO`, written in Structured Text and shipped as the library `quantic-control` 1.0.0. A user puts a block into the project and sees its statements, so nothing about the control law is hidden, the debugger goes inside it, and a stored project keeps the version that it has. Neither the contract nor the language profile changes.

1. PID in the standard form with setpoint weight and filtered derivative of the measured value. The user chooses the discrete form: backward difference, Tustin or forward difference. The block measures the time between its calls itself, so a period that is typed in twice cannot be wrong.
2. Output limits, anti-windup by back-calculation with a tracking time, a tracking input for an outer loop, manual and automatic without a bump, parameter changes without a bump, direct and reverse action.
3. A bad measured value holds the output, and the return of a good one gives no kick. Settings that make no sense are named by an output and hold the output too. No tuning value has a default.
4. Ratio station with limits and the same rule for a bad value. Cascade: two PID blocks, shown in the example, with the rules for the outer loop.
5. Library in the API and a page that adds a block to the project. The check says when a block with the identity of the library was changed.
6. An example with a tank as a program of its own: setpoint step, disturbance, manual, lost measurement, and a cascade.

Acceptance:

- All three discrete forms agree with the difference equation in the polynomial form of the literature, written separately, for random signals and parameters.
- Hand-computed steps on an integrating process, and the closed solution of the continuous loop: the error falls with the period as the order of the method says.
- Saturation: the recovery time with and without anti-windup, and the integral at the limit against its stationary value.
- Manual to automatic, automatic to manual, a change of each parameter, bad value and back: no jump of the output beyond the change that the signals themselves give.
- Uneven times between calls, two calls in one scan, an interrupted task, a restart and a checkpoint.
- Refused or named: limits the wrong way round, negative times and gains, a forward difference that is not stable.
- A browser journey adds the PID to a project, runs the example and walks into the block.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/pid-in-a-controller.md`, explaining what each part does, how a differential equation becomes a statement, windup, bumpless transfer, the cost of a slow task, and why nobody can give you safe tuning values.
Change record: none

### WP-5.15 Instrumentation, overrides with a trace, and task monitor

Status: [ ] Not started
Lane: E and U (Claude, lane B)
Depends on: WP-5.09, WP-5.12, WP-5.13, WP-5.14
Owned paths: `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/automation/study.py`, `packages/py/qe_core/tests/automation/**`, `packages/py/qe_report/src/qe_report/plc/**`, `packages/py/qe_report/tests/plc/**`, `packages/py/qe_api/tests/v1/test_api_automation.py`, `apps/web/src/power/automation/**`, `apps/web/tests/power/automation/**`, `apps/web/e2e/automation/**`, `examples/automation/**`, `tests/integration/automation/**`, `docs/specs/controller-overrides.md`, `docs/specs/automation-studies.md`, `docs/specs/plc-debugger.md`, `docs/specs/controller-tasks.md`, `docs/specs/controller-runtime.md`, `docs/research/automation/capability-register.md`

Three views that an engineer needs at commissioning: where each signal comes from and goes to, what was held by hand and when, and what each task did at a chosen moment. No contract changes. The form of a study gets one optional field, as in WP-5.13.

1. Signal list of a controller: for each tag its sources (channel, program, motor starter, or only a study) and its users (programs, channel, coil, event task, field device). Conflicts and gaps are named: several sources, no source, nobody reads it. Forms for field devices and their tags.
2. Overrides in a study of a task or of a CPU: a tag or an open port is held at a value from one time to another. They belong to the input hash, and the result, the report and the chart say that this is a run with overrides, when each one acted, and how often and since when the program or the plant wanted something else.
3. In a debug session overrides have to be switched on first. The session keeps a list of what was held, changed and released and at which scan, and this list can become a study that gives the same run again.
4. Task monitor: for a chosen moment the state of each task (runs, interrupted, waits, in the queue, not released, controller off), since when, its last and its next release, beside the schedule that exists.
5. From a chosen moment of a result: add a restart or an override to a copy of its study.

Acceptance:

- Hand cases for both kinds of study: an input, an output that the program writes differently, a coil, a feedback, a tag of a channel, a trigger of an event task; start and end at a scan boundary and between two; after the end an input shows the plant again and an output the next value of its program.
- An override goes through a restart. Two that overlap on one tag, a wrong type, an unknown tag and times outside the study are refused by name.
- A session with overrides and the study made from its list give the same tags at every scan.
- Results without overrides stay the same, value by value.
- Wrong wiring of a device, two sources of one tag and a signal that does not fit its tag are shown at their place.
- The state of the tasks at a moment agrees with the schedule at every boundary of it, checked by an independent walk over the segments.
- A browser journey holds a feedback in a session, keeps it as a study, runs it and finds the override in the chart, the table and the report.
- Review by ChatGPT: no open P0 or P1 finding on the head commit.

Learning note: `docs/learning/commissioning-overrides-and-task-monitor.md`, explaining an I/O check, what a force does and does not prove, why each one has to be written down, and how to read the load of a CPU.
Change record: none

---

## 16. Phase 4: solar plants

Peter handed Phase 4 to Claude on 2026-12-30. The scope and its evidence are in `docs/plan/PHASE-4-SOLAR.md`, which replaces the draft of PR #90 and the stand-alone app of PR #91.

### WP-4.90 Contract Change CC-21 and the solar workbench

Status: [x] Done | implemented by Claude | commit be65c97 | 2026-12-30
Lane: Product owner (Claude), reviewed by ChatGPT
Depends on: none
Owned paths: `contracts/pv/solar*.schema.json`, `packages/py/qe_pv/**`, `packages/py/qe_core/src/qe_core/solar.py`, `packages/py/qe_core/src/qe_core/validation.py`, `packages/py/qe_core/src/qe_core/results/__init__.py`, `packages/py/qe_api/**`, `packages/py/qe_report/src/qe_report/pv/**`, `apps/web/**`, `examples/solar_mine/**`, `docs/api/v1.md`, `docs/contracts/solar-v1.md`, `docs/plan/PHASE-4-SOLAR.md`, `docs/release/**`, `README.md`

Solar plants inside the workbench: contracts, engine, weather and equipment, operation of a mine, API, exports, screens, and the link to the load flow. CC-21 adds the schemas `pv/solar*`; no existing schema changes. The start page switch of WP-3.59 travels in the same branch, because the screens stand on it.

Acceptance: every CI check passes on the PR head, the ownership check included; every finding of the independent review is fixed or answered with evidence; Peter merges.

Learning note: `docs/learning/solar-plant-engine.md`
Change record: none

### WP-4.91 Contract Change CC-22 and the remaining solar capabilities

Status: [x] Done | implemented by Claude | commit 3018352 | 2026-12-30
Lane: Product owner (Claude), reviewed by ChatGPT
Depends on: WP-4.90
Owned paths: `contracts/pv/solar*.schema.json`, `packages/py/qe_pv/**`, `packages/py/qe_core/src/qe_core/solar.py`, `packages/py/qe_core/src/qe_core/validation.py`, `packages/py/qe_api/**`, `packages/py/qe_report/src/qe_report/pv/**`, `apps/web/**`, `examples/solar_mine/**`, `docs/api/v1.md`, `docs/contracts/solar-v1.md`, `docs/plan/PHASE-4-SOLAR.md`, `README.md`

What the coverage table of WP-4.90 names as missing: pumping, comparison with measured energy, uneven ground, optimisers, limits in kVA, drawings in, export peaks cut by the battery, modules that age differently, heat stored in modules, direct-current networks, rights of each data set, dust that differs from area to area. CC-22 only adds optional fields and new schemas `pv/solar*`, so projects of WP-4.90 stay valid.

Acceptance: each capability is tested against a reference that shares no code with it; every CI check passes on the PR head, the ownership check included; Peter merges.

Learning note: `docs/learning/solar-water-and-measurement.md`
Change record: [!] Changed design | due to CC-22 being the number of the automation model of WP-5.01, while original was CC-22 for these additions, as it was better for one number to mean one change: they are CC-23 | Claude | 2026-12-30

---

## 17. Phase 6: circuits and control, independent engine part

Authorized by Peter on 2026-12-31 ("Get started, keep going until you're done with your 33 packages", with automatic review by ChatGPT): build the packages that need no other phase, while Phases 3 and 4 are confirmed and Phase 5 is integrated. Requirements and reasons are in `docs/plan/PHASE-6-CIRCUITS-CONTROL.md` (WP-6.90). The approval includes Contract Change CC-24.

**Delivery.** The 33 packages are built in five batches. Each batch is one branch and one pull request of a delivery package, WP-6.91 to WP-6.95, with commits per package. One pull request per batch, and not per package, because the automatic review has a usage limit and Peter reads the result per batch. A package is Done when its delivery package is merged.

**Gate for each batch.** Every CI check is green on the head commit; `@codex review` has no open P0 or P1 finding on the head commit; the branch was merged with current main and the full test suite passed there.

**Isolation rule.** No package here changes `apps/web/**`, `packages/py/qe_api/**`, `packages/py/qe_cli/**`, `packages/py/qe_report/**`, `packages/py/qe_power/**`, `packages/py/qe_pv/**`, `packages/py/qe_plc/**`, `packages/py/qe_core/src/qe_core/results/**`, `packages/ts/canvas/**`, an existing contract or a workflow.

### WP-6.91 Delivery of batch 1: signal engine

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), automatic review by ChatGPT
Depends on: none
Owned paths: `packages/py/qe_circuit/**`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/benchmarks/circuit/**`, `docs/research/circuit/**`, `examples/circuit/**`, `tests/integration/circuit/**`, `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`, `PLAN.md` (section 17 only), `contracts/simulation/**`, `packages/py/qe_core/src/qe_core/simulation/**`, `packages/py/qe_core/tests/simulation/**`, `packages/ts/contracts/**`, `docs/contracts/simulation-v1.md`, `docs/contracts/proposals/cc-24-simulation-v1.md`, `pyproject.toml`, `uv.lock`

Delivers WP-6.00, WP-6.01, WP-6.02, WP-6.03, WP-6.05, WP-6.06, WP-6.10, WP-6.11, WP-6.12, WP-6.13.

Acceptance: the acceptance of every package it delivers, and the gate above.

Learning note: `docs/learning/circuit/batch-1-signal-engine.md`
Change record: none

### WP-6.00 Research register and speed benchmark

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-2.27 (Done, see archive)
Owned paths: those of WP-6.91

Research refresh and capability register: each SG and CG gap and each finding of the MATLAB and Proteus studies marked supported, limited, missing or deferred, with a target WP. Freeze the speed prototypes as a repeatable benchmark.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.01 Contract Change CC-24: simulation model v1

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.00
Owned paths: those of WP-6.91

Simulation model v1: blocks, components, typed ports (signal, electrical, digital, rotational), parameters with units, hierarchy, sample times, solver settings and separate drawing. Contract number CC-24 is the next free one on 31 December 2026. Also creates the empty package `qe_circuit`, so the shared files are touched once. Reject joined ports of different kinds, duplicate IDs and unit mismatches. Moving a symbol leaves the model hash unchanged.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.02 Model compiler

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.01
Owned paths: those of WP-6.91

Model compiler: check, resolve types and rates, open up hierarchy, sort by direct dependence, find algebraic loops, lay out states. Output is versioned JSON with source locations, as in WP-5.02. Same model gives byte-identical output; a loop is reported with the names of its blocks.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.03 Waveform store

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.01
Owned paths: those of WP-6.91

Waveform store: chunked binary data with a JSON header, both values kept at a jump, and a reduced view for plotting that never hides a spike. Test a 2-million-point run, partial runs and corrupted chunks.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.05 Fixed-step solvers, first blocks and terminal runner

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.02
Owned paths: those of WP-6.91

Fixed-step solvers (Euler, Heun, fourth-order Runge-Kutta) with the trial and commit rule, and 12 blocks: constant, step, ramp, sine, sum, gain, product, integrator, transfer function, state space, saturation, scope. A terminal runner, `python -m qe_circuit run model.json`, writes the data, a plot and a page of working, so each engine package can be tried before the screens exist. Error falls at the expected order when the step is halved.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.06 Parameters and expressions

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.02
Owned paths: those of WP-6.91

Parameters and expressions: a workspace of named values (`K = 12.5`) usable in any block field, with units, vectors and matrices. Own bounded parser, no code execution. Test unknown names, circular definitions and wrong dimensions.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.10 Variable-step and stiff solvers

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.05
Owned paths: those of WP-6.91

Variable-step solvers: explicit Runge-Kutta pair and an implicit method for stiff models, with tolerances per state. Compare with exact solutions and SciPy. Rejected steps leave no discrete change and no log entry.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.11 Discrete and multirate systems

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.05
Owned paths: those of WP-6.91

Discrete and multirate systems: sample times as exact fractions, hold, unit delay, discrete integrator, filter and transfer function. Two rates that meet at one instant give the documented order.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.12 Algebraic loops

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.02, WP-6.10
Owned paths: those of WP-6.91

Algebraic loops solved with Newton iteration and reported residual. Cases: one solution, no solution, many solutions. No silent delay is inserted.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.13 Events and discontinuities

Status: [x] Done | implemented by Claude | commit 1d7cd30 | 2026-12-31
Lane: E (Claude), in WP-6.91
Depends on: WP-6.10, WP-6.11
Owned paths: those of WP-6.91

Events: zero-crossing location, state reset, relay, switch, dead zone, hysteresis and friction. Bouncing ball and relay oscillator match exact event times; endless switching stops with an explanation.

Learning note: a section in the note of WP-6.91.
Change record: none

### WP-6.92 Delivery of batch 2: control mathematics

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), automatic review by ChatGPT
Depends on: WP-6.91
Owned paths: `packages/py/qe_circuit/**`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/benchmarks/circuit/**`, `docs/research/circuit/**`, `examples/circuit/**`, `tests/integration/circuit/**`, `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`, `PLAN.md` (section 17 only)

Delivers WP-6.14, WP-6.16, WP-6.17, WP-6.18, WP-6.19, WP-6.20.

Acceptance: the acceptance of every package it delivers, and the gate above.

Learning note: `docs/learning/circuit/batch-2-control-mathematics.md`
Change record: none

### WP-6.14 Subsystems and block library

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.06, WP-6.11, WP-6.13
Owned paths: those of WP-6.92

Subsystems, user blocks with parameters, enabled and triggered subsystems, and library growth: lookup tables, transport delay, PID with anti-windup, logic, noise source with a fixed seed, function block using the expression language.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.16 Linear system objects

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.06
Owned paths: those of WP-6.92

Linear system objects: transfer function, zero-pole-gain and state space, continuous and discrete, series, parallel, feedback and conversions. Compare with python-control; warn on badly conditioned conversions.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.17 Analysis numbers

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.16
Owned paths: those of WP-6.92

Analysis numbers: step, impulse, poles and zeros, root locus, Bode, Nyquist and Nichols data, gain margin, phase margin and bandwidth. Test several crossovers and unstable open loops, where a single margin misleads.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.18 Operating point and linearisation

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.12, WP-6.14, WP-6.16
Owned paths: those of WP-6.92

Operating point and linearisation of a drawn model between two chosen points. The linear model predicts a small step of the full model; blocks that cannot be linearised are named.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.19 Control design methods

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.17, WP-6.18
Owned paths: those of WP-6.92

Design methods: PID rules (Ziegler-Nichols, lambda, AMIGO), lead and lag, pole placement, LQR, observer and Kalman filter. Private check: Ogata, Example 12-2, page 840. Results are proposals to review, never written into the model without an explicit action.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.20 Bounded matrix language

Status: [x] Done | implemented by Claude | commit b5625d8 | 2026-12-31
Lane: E (Claude), in WP-6.92
Depends on: WP-6.06, WP-6.19
Owned paths: those of WP-6.92

Bounded matrix language, familiar to MATLAB users: matrices, `tf`, `ss`, `feedback`, `step`, `bode`, `margin`, `place`, `lqr`, scripts, loops and functions. Interpreted by us with limits on time and memory; no files, network or Python access. Unsupported commands are named. Runs from the terminal first.

Learning note: a section in the note of WP-6.92.
Change record: none

### WP-6.93 Delivery of batch 3: circuit engine

Status: [x] Done | implemented by Claude | commit 6ceda42 | 2026-12-31
Lane: E (Claude), automatic review by ChatGPT
Depends on: WP-6.91
Owned paths: `packages/py/qe_circuit/**`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/benchmarks/circuit/**`, `docs/research/circuit/**`, `examples/circuit/**`, `tests/integration/circuit/**`, `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`, `PLAN.md` (section 17 only)

Delivers WP-6.22, WP-6.23, WP-6.24, WP-6.27, WP-6.28.

Acceptance: the acceptance of every package it delivers, and the gate above.

Learning note: `docs/learning/circuit/batch-3-circuit-engine.md`
Change record: none

### WP-6.22 Linear circuit solver

Status: [x] Done | implemented by Claude | commit 2ec1d6b | 2026-12-31
Lane: E (Claude), in WP-6.93
Depends on: WP-6.02
Owned paths: those of WP-6.93

Linear circuit solver by modified nodal analysis: R, L, C, coupled inductors, independent and controlled sources, ideal op-amp. Operating point, DC sweep and AC. Floating nodes, voltage-source loops and missing ground are named in plain words.

Learning note: a section in the note of WP-6.93.
Change record: none

### WP-6.23 Circuit transients

Status: [x] Done | implemented by Claude | commit 2ec1d6b | 2026-12-31
Lane: E (Claude), in WP-6.93
Depends on: WP-6.10, WP-6.22
Owned paths: those of WP-6.93

Transient analysis: trapezoidal and Gear methods, step control, source corners never stepped over, initial conditions. Check RC and RLC against exact answers, and show trapezoidal ringing and its cure (Najm, section 5.5, page 257).

Learning note: a section in the note of WP-6.93.
Change record: none

### WP-6.24 Nonlinear devices

Status: [x] Done | implemented by Claude | commit 6ceda42 | 2026-12-31
Lane: E (Claude), in WP-6.93
Depends on: WP-6.23
Owned paths: those of WP-6.93

Nonlinear devices: diode, Zener, BJT, MOSFET, op-amp with limits, temperature. Newton iteration with damping, gmin and source stepping. Compare with ngspice on the same netlist. Private checks: Sedra and Smith, 5th edition, Examples 4.3 and 5.4.

Learning note: a section in the note of WP-6.93.
Change record: none

### WP-6.27 SPICE netlists and part library

Status: [x] Done | implemented by Claude | commit 2ec1d6b | 2026-12-31
Lane: E (Claude), in WP-6.93
Depends on: WP-6.24
Owned paths: those of WP-6.93

SPICE netlist import and export for a listed subset, and a model library with source and rights for each part. Vendor models are loaded by the user, not shipped. Unsupported cards are listed.

Learning note: a section in the note of WP-6.93.
Change record: none

### WP-6.28 Sweeps, tolerance, noise and distortion

Status: [x] Done | implemented by Claude | commit 2ec1d6b | 2026-12-31
Lane: E (Claude), in WP-6.93
Depends on: WP-6.24
Owned paths: those of WP-6.93

Parameter sweep, tolerance (Monte Carlo) study, noise, Fourier and distortion analysis.

Learning note: a section in the note of WP-6.93.
Change record: none

### WP-6.94 Delivery of batch 4: converters and machines

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), automatic review by ChatGPT
Depends on: WP-6.92, WP-6.93
Owned paths: `packages/py/qe_circuit/**`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/benchmarks/circuit/**`, `docs/research/circuit/**`, `examples/circuit/**`, `tests/integration/circuit/**`, `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`, `PLAN.md` (section 17 only)

Delivers WP-6.29, WP-6.30, WP-6.31, WP-6.32, WP-6.33.

Acceptance: the acceptance of every package it delivers, and the gate above.

Learning note: `docs/learning/circuit/batch-4-converters-and-machines.md`
Change record: none

### WP-6.29 Signals and circuit solved together

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), in WP-6.94
Depends on: WP-6.14, WP-6.24
Owned paths: those of WP-6.94

Signals and circuit solved together: sensors, controlled sources and gate signals inside one trial step. Compare a closed loop with the same loop written as pure equations.

Learning note: a section in the note of WP-6.94.
Change record: none

### WP-6.30 Ideal switch solver

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), in WP-6.94
Depends on: WP-6.13, WP-6.29
Owned paths: those of WP-6.94

Fast ideal-switch solver: exact switching instants, consistent diode states after each change, one solved matrix per switch position. Report impossible states such as a shorted source.

Learning note: a section in the note of WP-6.94.
Change record: none

### WP-6.31 Converter library

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), in WP-6.94
Depends on: WP-6.30
Owned paths: those of WP-6.94

Converter library: diode and thyristor rectifiers, buck, boost, buck-boost, H-bridge, three-phase inverter, sine and space-vector PWM; each as switched and averaged model. Private checks: Mohan, Example 7-1 (page 176) and section 7-3.

Learning note: a section in the note of WP-6.94.
Change record: none

### WP-6.32 Losses and temperature

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), in WP-6.94
Depends on: WP-6.31
Owned paths: those of WP-6.94

Losses and temperature: conduction and switching energy from user tables, thermal network, heatsink sizing. Energy in equals energy out plus loss plus storage.

Learning note: a section in the note of WP-6.94.
Change record: none

### WP-6.33 Rotational ports and machines

Status: [x] Done | implemented by Claude | commit a613424 | 2026-12-31
Lane: E (Claude), in WP-6.94
Depends on: WP-6.13, WP-6.29
Owned paths: those of WP-6.94

Rotational ports and machines: DC, induction and permanent-magnet synchronous motors, shaft, gearbox, fan and pump loads. Check the free-acceleration shape in Krause, section 3.7.

Learning note: a section in the note of WP-6.94.
Change record: none

### WP-6.95 Delivery of batch 5: digital circuits and microcontroller

Status: [ ] Not started
Lane: E (Claude), automatic review by ChatGPT
Depends on: WP-6.91, WP-6.93
Owned paths: `packages/py/qe_circuit/**`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/benchmarks/circuit/**`, `docs/research/circuit/**`, `examples/circuit/**`, `tests/integration/circuit/**`, `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`, `PLAN.md` (section 17 only)

Delivers WP-6.35, WP-6.36, WP-6.37, WP-6.39, WP-6.40, WP-6.41, WP-6.42.

Acceptance: the acceptance of every package it delivers, and the gate above.

Learning note: `docs/learning/circuit/batch-5-digital-circuits-and-microcontroller.md`
Change record: none

### WP-6.35 Event-driven logic simulator

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.02
Owned paths: those of WP-6.95

Event-driven logic simulator: low, high, unknown and floating, with drive strengths, delays, glitches and bus conflicts. Same input gives the same event order. Endless zero-delay loops are stopped and named.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.36 Logic library

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.35
Owned paths: those of WP-6.95

Logic library: gates, flip-flops, counters, registers, decoders, memories and displays. Setup and hold violations are reported.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.37 Mixed coupling

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.24, WP-6.35
Owned paths: those of WP-6.95

Mixed coupling: logic outputs drive the circuit through family voltage, resistance and edge time; circuit voltages become logic through thresholds with hysteresis. The analogue solver steps exactly onto each crossing.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.39 ATmega328P core

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.35
Owned paths: those of WP-6.95

ATmega328P core (Arduino Uno): full instruction set, memories, interrupts and exact cycle counts, loading HEX and ELF. Run every instruction with random operands against avr8js; any difference is settled with the manufacturer's manual. Record speed.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.40 Microcontroller peripherals

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.37, WP-6.39
Owned paths: those of WP-6.95

Peripherals: ports, timers with PWM, ADC, serial, SPI, I2C, external interrupts, EEPROM, watchdog. Pin voltage and ADC input go through the mixed coupling.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.41 Virtual parts

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.36, WP-6.40
Owned paths: those of WP-6.95

Virtual parts as models: LED, button with bounce, keypad, LCD, seven-segment, servo, stepper, H-bridge with DC motor, ultrasonic and temperature sensors, serial terminal.

Learning note: a section in the note of WP-6.95.
Change record: none

### WP-6.42 Debugger engine

Status: [ ] Not started
Lane: E (Claude), in WP-6.95
Depends on: WP-6.39
Owned paths: those of WP-6.95

Debugger engine: run, pause, step, breakpoints, registers, memory, variables and C source lines from ELF. Paused firmware stops circuit time too.

Learning note: a section in the note of WP-6.95.
Change record: none

---

## 18. Phase 6 screens: first control loop and first schematic

Authorized by Peter on 2026-12-31: build WP-6.04, WP-6.07, WP-6.08 and WP-6.09, then WP-6.25 and WP-6.26, one after the other. Each package has its own pull request and automatic review by ChatGPT; Claude merges it when every check is green and no finding is open. The entries are added to this section one at a time. Requirements and reasons are in `docs/plan/PHASE-6-CIRCUITS-CONTROL.md`.

**Paths.** The screens are in `apps/web/src/power/circuits/`. No package here changes `apps/web/src/power/diagram/**` or `apps/web/src/power/automation/**`, a contract or a workflow. The first screens need a shared canvas in the plan (WP-5.39); the circuits folder has a drawing surface of its own until that package exists.

### WP-6.04 Simulation runs in the shared job system

Status: [x] Done | implemented by Claude | commit ea8387d | 2026-12-31
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.02, WP-6.03, WP-5.03
Owned paths: `packages/py/qe_api/**`, `packages/py/qe_circuit/**`, `tests/integration/circuit/**`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `tools/ci/check_repository.py` and `tools/ci/tests/test_guards.py` (the API may use the circuit engine, as it may use the other engines), `pyproject.toml`, `uv.lock`

A project holds circuits: `circuits.json` with models and drawings of CC-24. A run of one circuit goes through the `/api/v1` jobs and the result store, with progress, cancel, input hash and paged waveforms.

1. Document `circuits.json`: a list of circuits, each with a model and a drawing that follow their contracts. Checked before it is saved; warnings do not stop saving.
2. Catalogue of the elements for an editor: ports, fields, units, limits and help, from the registered classes and not from a second list.
3. Check of a draft: the model compiled, every problem with element and field. Nothing runs and nothing is written.
4. Run, progress, cancel, list of runs, result, replay from the stored inputs.
5. Waveforms by signal and time range: a reduced view for the screen that keeps every spike, and the raw values page by page.

Acceptance:

- All power, solar and automation API tests pass unchanged.
- The same model through API and terminal gives the same values and the same input hash; moving a symbol changes neither.
- A cancelled or failed run never looks successful and leaves no half-written waveform behind.
- An older revision, an unknown circuit and an invalid model are refused before the engine starts.
- Measurements over a page range equal those from the file.

Learning note: `docs/learning/circuit/simulation-in-the-workbench.md`
Change record: none

### WP-6.07 Block diagram editor

Status: [ ] Not started
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.04, WP-5.04
Owned paths: `apps/web/src/power/circuits/**`, `apps/web/tests/power/circuits/**`, `apps/web/e2e/power/circuits.spec.ts`, `apps/web/playwright.config.ts`, `apps/web/src/power/App.tsx`, `apps/web/src/power/api.ts`, `apps/web/src/power/store.ts`, `apps/web/src/power/shell/Dialogs.tsx`, `packages/py/qe_api/**`, `packages/py/qe_circuit/**`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`

A view "Circuits" in the workbench: draw a control loop from an empty sheet, give every block its values, save it, and see what is still missing at the block itself.

1. Circuits of the project in the tree: new, rename, copy, delete. The document `circuits.json` takes part in save, undo, redo and the question about unsaved changes like every other document.
2. Library with search over names and equations, by group, from the engine's catalogue. Place a block by a click, by dragging, or with the keyboard.
3. Drawing: connect an output with one or more inputs, routes with right angles, branch points, move, turn, mirror, name, copy and paste, delete. A block whose number of inputs follows from a field changes its ports, and lines to a port that is gone are named before they go.
4. Dialog on double click: fields with unit, limits and help of the engine, expressions with parameters of the circuit, the equation of the block, and a tab with the same data as JSON.
5. Parameters of the circuit and settings of the solver in dialogs of their own.
6. The draft is checked a moment after each change. A problem is written at its block, in a list, and in the output window, and leads to its field.
7. Every step can be done with the keyboard alone.

Acceptance:

- The servo loop of `examples/circuit/` drawn from an empty sheet has the same input hash as the example, saved by the browser.
- Undo and redo restore model and drawing together. Moving or turning a block does not change the model.
- An output cannot be joined to an output, nor two outputs to one input, and the reason is said.
- The same loop drawn with the keyboard alone in an end-to-end test.
- No blue hue, no information by colour alone, every field with its unit, every control with a name.

Learning note: `docs/learning/circuit/block-diagram-editor.md`
Change record: none

### WP-6.08 Scope and signal viewer

Status: [ ] Not started
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.03, WP-6.04, WP-6.07
Owned paths: `apps/web/src/power/circuits/**`, `apps/web/tests/power/circuits/**`, `apps/web/e2e/power/scope.spec.ts`, `apps/web/playwright.config.ts`, `apps/web/src/power/App.tsx`, `apps/web/src/power/api.ts`, `apps/web/src/power/shell/Dialogs.tsx`, `packages/py/qe_api/**`, `packages/py/qe_circuit/**`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`

Run a circuit in the workbench and read its signals.

1. Run, progress in simulated time, cancel, list of stored runs with current or stale, problems in the output window.
2. Several axes one above the other with one time axis: each signal on the axis the user gives it, with its unit. Zoom and shift in time with mouse, wheel and keys. The values come from the reduced view of the service, again for every zoom.
3. Two cursors with the value of every signal, the difference and the time between them.
4. Readings of every signal from the raw values: least, greatest, mean, effective value, final value, overshoot, time of the peak, rise time, settling time to a band of 2 or 5 percent, over the whole run or the part on the screen.
5. A second run beside the first, with its readings and with what differs in the two models.
6. Export: raw values as CSV, the picture as SVG and PNG. A stale run is marked in both and asked about.

Acceptance:

- Readings equal an independent calculation from the raw rows, and the closed formulas of a second-order system for the servo loop.
- A spike of a single row is visible at every zoom.
- No reading is taken from the reduced view: the readings do not change with the zoom unless the user asks for the part on the screen.
- A run that was cancelled, or belongs to older inputs, is never shown without saying so.
- Cursors, zoom and choice of signals with the keyboard alone in an end-to-end test.

Learning note: `docs/learning/circuit/scope-and-readings.md`
Change record: none

### WP-6.09 Servo loop from the empty sheet to the record

Status: [ ] Not started
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.05, WP-6.07, WP-6.08
Owned paths: `packages/py/qe_report/src/qe_report/circuit.py`, `packages/py/qe_report/tests/test_circuit_report.py`, `packages/py/qe_cli/**`, `packages/py/qe_circuit/**`, `packages/py/qe_api/**`, `tests/integration/circuit/**`, `examples/control_servo/**`, `apps/web/src/power/circuits/**`, `apps/web/src/power/api.ts`, `apps/web/tests/power/circuits/**`, `apps/web/e2e/power/servo.spec.ts`, `apps/web/playwright.config.ts`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `uv.lock`

The first complete piece of Phase 6: one control loop in browser, terminal and API with the same numbers, and one page that a colleague can check with paper and pencil.

1. `qe circuit check` and `qe circuit run` on a project folder, with the functions that the API uses.
2. Report of a run, one A4 page as PDF and the same as Markdown: what was calculated, parameters, blocks with their equations, the curves, the readings with the numbers put into their formulas, the signals of one instant with their working, settings of the solver, versions and fingerprint. What does not fit the page is counted and named, never dropped in silence.
3. The report in the workbench, with the values that the user gave as the end of a step. An older or broken run says so on the page.
4. Example project `examples/control_servo/` that opens in the workbench.

Acceptance:

- Browser, terminal and API give the same input hash, the same rows and the same readings.
- Every number of the report equals the result it was made from.
- End-to-end test: empty sheet, drawing, run, readings against the closed formulas, save, reload, replay without a difference, and the terminal on the saved folder.
- Private check: Ogata, Example 5-2 (pass or fail only).

Learning note: `docs/learning/circuit/servo-from-sheet-to-record.md`
Change record: none

### WP-6.25 Schematic editor

Status: [ ] Not started
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.07, WP-6.93, WP-6.94, WP-6.95
Owned paths: `apps/web/src/power/circuits/**`, `apps/web/tests/power/circuits/**`, `apps/web/e2e/power/schematic.spec.ts`, `apps/web/playwright.config.ts`, `apps/web/src/power/App.tsx`, `apps/web/src/power/api.ts`, `apps/web/src/power/shell/Dialogs.tsx`, `packages/py/qe_circuit/**`, `packages/py/qe_api/**`, `packages/py/qe_cli/**`, `packages/py/qe_report/src/qe_report/circuit.py`, `packages/py/qe_report/tests/test_circuit_report.py`, `tests/integration/circuit/**`, `examples/circuit_amplifier/**`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/sources/entries/**`, `uv.lock`

Circuit parts on the sheet of WP-6.07: terminals, wires that join, values as they are printed on parts, and the checks a drawing needs before it is simulated or built.

1. Symbols for resistor, capacitor, inductor, sources, meters, diodes, transistors, amplifiers, switches, machines and logic, in two styles: IEC and ANSI. Every other element of the catalogue gets a box with named terminals. The style is a setting of the screen and changes no model.
2. Wires: join terminals with terminals or with a wire, junction dots, a net keeps its name when it is joined or parted. A net can be shown as labels at its terminals instead of wires.
3. A group of equal nets between two parts in one step, named D0 to D7: the bus of this version. It is shown as labels.
4. Values: `4k7`, `100n`, `2u2`, `0R1`, `3V3` as well as numbers with units. Shown with their prefix and unit at the symbol.
5. Reference names R1, C1, Q1 when a part is placed, and a command that numbers a sheet anew from left to right and from top to bottom.
6. Sheets: a part of the circuit on a sheet of its own with terminals to the outside, entered and left with a click or a key.
7. Electrical rule check by the engine: terminals and nets without a partner, parts with both ends on one net, no ground, outputs against each other, besides what the compiler finds.
8. Bill of materials: equal parts together with their names and number, as CSV, in browser and terminal.

Acceptance:

- An amplifier stage drawn from an empty sheet gives the same input hash as the example model and the operating point of the engine.
- Joining, parting and deleting keeps every net consistent: after any sequence of edits the model passes the contract check (random test).
- Every value code of the table reads as its number, and back.
- Each rule has a drawing that breaks it and one that does not.
- The same stage drawn with the keyboard alone in an end-to-end test.

Learning note: `docs/learning/circuit/schematic-editor.md`
Change record: none

### WP-6.26 Virtual instruments

Status: [ ] Not started
Lane: C (Claude), automatic review by ChatGPT
Depends on: WP-6.08, WP-6.24, WP-6.25
Owned paths: `packages/py/qe_circuit/**`, `packages/py/qe_api/**`, `packages/py/qe_cli/**`, `tests/integration/circuit/**`, `examples/circuit_filter/**`, `apps/web/src/power/circuits/**`, `apps/web/tests/power/circuits/**`, `apps/web/e2e/power/instruments.spec.ts`, `apps/web/playwright.config.ts`, `apps/web/src/power/App.tsx`, `apps/web/src/power/api.ts`, `apps/web/src/power/shell/Dialogs.tsx`, `docs/api/v1.md`, `docs/specs/circuit/**`, `docs/learning/circuit/**`, `docs/sources/entries/**`

Instruments that are parts of the drawing: placed, joined and read like those on a bench, with the load that a real one puts on the circuit.

1. Voltmeter and ammeter with inner resistance and capacitance, oscilloscope with up to four channels, signal generator with output resistance, power meter, Bode plotter.
2. Loading is part of the calculation and can be switched off for each instrument, so that both answers can be compared. Usual values carry their source.
3. Two ways to measure: at rest, and over a run. Over a run: mean, effective value, frequency and peak to peak over the last whole periods, so that the beginning does not count; the power meter also gives active power, apparent power and power factor.
4. Bode plotter: size and phase of the answer over frequency, with the corner frequencies.
5. Readings stand beside the instrument on the sheet, and on a page with all instruments. They are marked as old as soon as the circuit changes.

Acceptance:

- A voltmeter of 10 megohm on a divider of two resistors of 10 megohm reads a third and not a half of the voltage; without loading it reads the half.
- Power, power factor and frequency of a resistor with a coil at 50 Hz equal the closed formulas, whatever the beginning of the run was.
- The corner frequency of a low pass equals 1 / (2 pi R C), and with the load of the plotter the value of the loaded circuit.
- An instrument without a circuit, or a study that does not suit the circuit, is refused with the name of the element.
- Browser and terminal give the same readings; end-to-end test with keys alone.

Learning note: `docs/learning/circuit/virtual-instruments.md`
Change record: none
