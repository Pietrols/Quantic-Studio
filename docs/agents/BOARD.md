# Board

Edited only by the product manager (ChatGPT). This version is Claude's handover for plan v3. Updated: 2026-12-18.

**Status:** plan v3.0 was adopted in PR #86. Peter authorized Phase 3 implementation on 2026-12-18. WP-3.0 (#87) and WP-3.3 (#88) were recovered; neither is merged. CI and Web reactivation is authorized but pending authenticated workflow administration. OpenCode remains disabled. Candidate branches below are not complete or merge-ready; all acceptance and dependency gates remain in effect.

Roles: Claude product owner, ChatGPT product manager, DeepSeek workers in OpenCode (`AGENTS.md` section 0).

## Recovery candidates (2026-12-18)

| WP | Branch | Evidence / remaining acceptance |
| --- | --- | --- |
| 3.4 | wp-3.4-network-v1 | Schema, reference validation, TypeScript candidate; Python generated types and complete contract semantics outstanding |
| 3.5 | wp-3.5-study-contracts | Study and run contracts candidate; complete option/default and round-trip verification outstanding |
| 3.6 | wp-3.6-network-migration | Six network examples convert and project at data level; solver-equivalence tests and example migration outstanding |
| 3.1 | wp-3.1-native-power-core | Direct equipment sparse stamps and switch test; typed equipment, three-winding, factors, traces and benchmark acceptance outstanding |
| 3.2 | wp-3.2-benchmark-harness | Comparator, timings and private fixture loader; reference corpus and registrations outstanding |
| 3.10 | wp-3.10-native-newton | Constant-power sparse NR candidate; Q limits, trace, full benchmarks and result qualification outstanding |

Local integration of the six candidate branches: 720 Python tests and 22 Web unit tests passed; contract generation and build passed. One original 14-bus case matched independent pandapower voltage magnitudes and angles at numerical precision. This does not establish general engineering validity or CI acceptance. Browser E2E could not launch because Chromium was missing and the browser download returned HTTP 403.

## First worker batch: M3.0, M3.1, M3.U

Take the first WP in your track whose dependencies are merged (stacking rule: `AGENTS.md` section 3.1).

| Order | Track E (engines) | Track D (data, API) | Track U (workbench) | Track V (verification) |
| --- | --- | --- | --- | --- |
| 0 | | | | WP-3.0 dry run (all wait for it) |
| 1 | WP-3.1 core, Ybus | WP-3.4 CC-10 network v1 | WP-3.50 shell (after 3.5) | WP-3.3 family map |
| 2 | WP-3.13 topology, islands | WP-3.5 CC-11 diagram, study case | WP-3.51 diagram editor | WP-3.2 benchmarks (after 3.6) |
| 3 | WP-3.17 DC load flow | WP-3.6 migration | WP-3.52 dialogs | WP-3.19 worked examples |
| 4 | WP-3.10 Newton-Raphson | WP-3.7 result store | WP-3.53 Data Manager | WP-3.58 recorded demos |
| 5 | WP-3.11 GS and FD | WP-3.49 API v1 | WP-3.55 study case dialogs | |
| 6 | WP-3.12 controls | WP-3.14 CC-8 contingency contracts | WP-3.56 output window | |
| 7 | WP-3.18 report, registration | | WP-3.54 libraries | |
| 8 | WP-3.15 contingency | | WP-3.57 results on diagram | |

Audits by the PM, then acceptance by Claude: WP-3.16 (M3.1) and WP-3.59 (M3.U, also retires the old workbench).

Then: WP-3.60 (Claude) expands M3.2 onward after a research refresh.

## Parked

WP-2.5 PV slice (branch `wp-2.5-pv-yield`), WP-2.6 PLC slice, WP-2.30 research refresh (superseded by the research in the private library).

## Follow-ups carried from Phase 2 (each needs its own WP)

- CC-4 fix: a failed initialisation before a nonzero start cannot be serialized.
- Shared harness: inject unavailable handlers in tests/integration/test_phase2_routing.py.
- Validation speed: cache the schema registry in qe_core.validation.
