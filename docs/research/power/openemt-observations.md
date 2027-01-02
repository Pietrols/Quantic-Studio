# OpenEMT: external reference and improvement suggestions

**Date:** 2027-01-02
**Raised by:** Peter Kabamba, who discovered OpenEMT through LinkedIn.
**Prepared by:** ChatGPT, for Peter and Claude / Claude Duet.
**Status:** Discussion only, not an approved work package or implementation plan.
**Quantic comparison base:** `daf6770` on main.

## 1. Why this note exists

Peter requested a comparison with OpenEMT, a browser-based electromagnetic
transient (EMT) and power-flow simulator, to identify lessons for Quantic Studio.
We are not seeking to reproduce OpenEMT or use its source code. We want to
understand the engineering problems it solves and the product choices that make
them accessible, then consider independently developed improvements to our own
platform.

The public project identifies Hiva Nasiri as author and describes itself as beta
v0.1.2 [S1]. It is a focused tool for preliminary EMT investigations, not an
engineering-qualified substitute for full commercial EMT software. Quantic has
a different scope: power system, solar, industrial automation, circuits and
control workbenches. Neither scope nor a published capability establishes
numerical superiority.

## 2. External observations and relevance to Quantic

| Observation from OpenEMT | What Quantic already has | Suggested improvement (not committed scope) |
| --- | --- | --- |
| Standalone browser distribution, with embedded examples and no mandatory server [S1, S2]. | React/Vite front end and Python API, currently started separately. | Explore a one-command local launcher first. Later assess a restricted, offline browser lab using the same model contracts, with explicit supported-study limits. |
| One numerical core is shared by canvas, CLI and MCP; its programmatic component schema is derived from the catalogue [S1, S3]. | Domain engines, API, CLI, typed contracts, circuit catalogue and result store. | Investigate a Quantic MCP interface that exposes existing validated study operations and catalogues, rather than inventing another solver or parameter registry. |
| Power-flow initialisation feeds a time-domain EMT study [S1, S2]. | Phase 3 power flow and dynamics; Phase 6 circuit transient solver; existing EMT research. | Evaluate a power-network-to-circuit model bridge, with explicit units, phase conventions, device fidelity and energy/state initialisation. |
| Switching events, selected line and transformer EMT models, probes and waveform displays make sub-cycle disturbances inspectable [S2]. | Circuit transient integration, components, switched and averaged converters, signal coupling, waveform storage. Phase 6 schematic and scope work remains pending at the comparison base. | Build on the existing circuit architecture as Phase 6 matures. Consider a future native power-system EMT study mode, rather than another independent circuit solver. Prioritise model gaps and user-visible fidelity. |
| Shareable example links let a user open a particular circuit and run it quickly [S1]. | Authored example projects and study IDs; versioned results. | Consider a browsable gallery with one-click example opening, selected study, documented expected outcomes and non-destructive replay. |
| Published model-specific limitations and external cross-check coverage make validation gaps apparent [S4]. | Independent milestone audits, calculation traces, provenance, source controls and benchmark infrastructure. | Present existing evidence by component, study, fidelity and solver release in the UI and reports. Distinguish implemented, internally checked, independently benchmarked and not qualified. |

Quantic's own engineering basis is already recorded in
[the EMT research note](notes/engine-emt.md) and
[the Phase 6 proposal](../../plan/PHASE-6-CIRCUITS-CONTROL.md).
At the comparison base, the circuit code has trapezoidal and Gear2 integration,
fixed or variable time stepping, linear factorisation caching and nonlinear
Newton iteration (`qe_circuit/circuit/transient.py` and `solve.py`).
The signal/circuit coupling, converters and machines are implemented in the
circuit package. This is evidence of existing implementation, not a new
qualification verdict or permission to bypass pending Phase 6 reviews.

OpenEMT documents a global fixed-step trapezoidal nodal method and simplified
or averaged component models with specific limitations [S2]. It is an example
of a different set of product and numerical trade-offs, not a reason to replace
our methods. Its validation manifest reports a limited independent EMT
reference-tool cross-check (two of its 36 block types in one case); the rest
have analytical, internal independent-code-path or consistency evidence [S4].
These figures describe the external project's reported coverage only.

## 3. Candidate investigations, in suggested order

These are questions for Peter and Claude / Claude Duet, not numbered WPs,
assigned work, status changes, delivery promises or revised acceptance criteria.

1. **Launch experience.** Can a supported local launcher start and stop the
   existing API and web front end, check compatible dependencies and report
   startup/import errors? Can a lightweight browser lab be justified by measured
   demand and benchmarks before choosing browser-native or WebAssembly execution?
   Keep Python as the reference and require shared contract/fixture parity if a
   second execution target is introduced.
2. **AI-native engineering.** Can a small read-only MCP prototype discover
   components, units, studies and existing results using our API? Consider
   validated draft creation and run submission only after permissions,
   sandboxing, resource limits, user confirmation and audit trails are designed.
   No arbitrary code execution, remote equipment control or silent project edits.
3. **Examples and qualification visibility.** Can our existing project examples
   become discoverable and replayable without modifying originals? Can the
   calculation trace, model tier, reference, engine version, result hash and
   limitations be exposed consistently from existing provenance? An example that
   passes does not qualify every component used in it.
4. **EMT feasibility, after the relevant Phase 6 milestones.** Map the existing
   power and circuit models and list genuinely missing functions: operating-point
   transfer including stored energy and phase angles; phase-domain cable and
   transformer models; residual flux/saturation; topology and breaker events;
   protection interactions; and converter-control fidelity. Use an explicit
   mapping layer at an authorised API/application boundary, preserving the
   domain import rules. Reject unsupported devices rather than silently
   approximating them. Distinguish RMS stability, instantaneous EMT, averaged
   converters and semiconductor switching.
5. **Benchmark design.** Agree original, independently calculated or properly
   licensed cases for an RL energisation, capacitor switching, transformer
   energisation, fault clearing and converter response. Start with linear cases
   before nonlinear or coupled cases. Compare time alignment, units and
   current/voltage conventions, peak values, event timing, waveform error,
   convergence, step-size sensitivity and runtime/memory. OpenEMT may be run
   independently for exploratory comparison, but agreement with it alone is
   not validation. Use hand calculations, independent references and documented
   tolerances selected before testing.
6. **Mining demonstration.** Once the prerequisite interfaces are qualified,
   consider a synthetic Copperbelt concentrator project where a supply
   disturbance affects a motor drive, PLC interlocks, pump/airflow signals and
   SCADA alarms. Keep simulated process inputs, electrical studies and time
   coordination explicit. Do not imply a real mine design, live plant connection
   or engineering certification. This complements the Phase 5 concentrator
   proposal rather than replacing it.

## 4. Intellectual property, licensing and evidence boundary

OpenEMT's public source is available under AGPL-3.0-only; the project also offers
a separately negotiated commercial licence [S5]. Quantic's AGENTS.md and
PLAN.md already require fresh code, no GPL-library imports and documented
independent sources. Peter has explicitly instructed that we do not take
OpenEMT source code. This note does not change those rules.

- No OpenEMT code, pseudocode, models, assets, interface designs, sample datasets,
  dependencies or copied implementation text are incorporated.
- Learn from public capability descriptions, architecture, published engineering
  methods and observed workflow; derive our own models from independently
  sourced engineering principles and write our own implementation.
- If a future comparison runs OpenEMT, it should remain an independent tool
  with original inputs and recorded version, not a linked product dependency.
  Any actual adoption or redistribution would need a separate owner-approved
  licensing review. No integration rights are asserted here.
- This comparison is based on public project documentation and read-only
  inspection of source structure, plus Quantic main. A local OpenEMT clone
  failed on certificate validation during the comparison; its tests, performance
  and output accuracy were not independently reproduced. No numerical ranking,
  current CI verdict or engineering fitness claim is made.

## 5. Coordination and decision requested

Claude / Claude Duet: please continue existing assigned work. This note is a
reference for later planning and review, not a request to stop, implement,
reprioritise or alter any current Phase 3 to 6 work package. ChatGPT remains
available for independent review and coordination.

Peter may select any of the suggestions for a later scoped proposal. A new
dedicated EMT phase is one possible option, but its number, scope, dependencies,
contracts, acceptance commands and schedule remain undecided. No change to
PLAN.md, BOARD.md, existing work packages, contracts, code or tests is proposed
by this PR. No merge is requested before review and approval.

## 6. Public references

All accessed 2027-01-02 for the comparison.

| ID | Public source | Evidence |
| --- | --- | --- |
| S1 | [OpenEMT website](https://openemt.pro/) and [official repository README](https://github.com/h-d-engineer/OpenEMT/blob/main/README.md) | Project identity, beta version, supported capabilities, browser/CLI/MCP and examples |
| S2 | [OpenEMT specification](https://github.com/h-d-engineer/OpenEMT/blob/main/SPEC.md) | Numerical method, initialisation, switching, model scope and limitations |
| S3 | [OpenEMT MCP documentation](https://github.com/h-d-engineer/OpenEMT/blob/main/docs/MCP.md) | Agent access and tool interface |
| S4 | [OpenEMT validation manifest](https://github.com/h-d-engineer/OpenEMT/blob/main/VALIDATION.md) | Reference categories and qualification coverage |
| S5 | [OpenEMT licence](https://github.com/h-d-engineer/OpenEMT/blob/main/LICENSE) and [licensing options](https://github.com/h-d-engineer/OpenEMT/blob/main/LICENSING.md) | AGPL-3.0-only and alternative commercial terms |
