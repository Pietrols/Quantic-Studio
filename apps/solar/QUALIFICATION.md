# Phase 4 local qualification and handover

Requirements source is [PR #90](https://github.com/Pietrols/Quantic-Studio/pull/90). Isolated implementation branch is `build/phase4-solar` (draft [PR #91](https://github.com/Pietrols/Quantic-Studio/pull/91)). All changes are under `apps/solar/`. Phase 3 PR #89 is still draft and open when checked on 30 December 2026, so no shared schema, engine, job registry or shell integrations are undertaken. Peter subsequently requested publication to PR #91 in small commits. No merge or retarget was performed.

The table below distinguishes exercised screening functionality from release findings. A finding is open until separately reviewed against the original plan. No milestone is declared commercially or electrically qualified.

| WP | Local implementation and evidence | Open release finding |
| --- | --- | --- |
| 4.00 | CC-5 archive/replay, existing PV regression, local fixture hashes, CLI/API and report tests | F01 Accept the shared baseline and replay on clean target installations. |
| 4.01 | Strict versioned study object, IDs, variant copies and archived legacy bytes | F02 Shared schemas and code generation, full migration/asset references and installed catalogue revisions. |
| 4.02 | Input preview, resource rights, strict CSV, raw/transformed hashes and optional alignment hashes | F03 Provider-specific provenance and independent validation of external datasets/licences. |
| 4.03 | UTC offsets, duration, kW/kWh conversion, gaps, leap-year, monthly boundary, declared interval quality and DST/irregular interval tests | F04 Shared quality schema and provider-specific quality evidence. |
| 4.04 | SPA, isotropic and supplied spectral/beam modifiers, optional horizon corrections | F05 Spectral response, incidence-angle loss of diffuse light, and equipment data. Direct light has a physical incidence-angle model. |
| 4.05 | Ross, PVWatts, thermal lag, DC conversion and explicit interval residual guards | F06 Detailed inverter efficiency/MPPT response, measured temperature and conversion references. |
| 4.06 | Two-worker bounded jobs, cancellation, stale variants, fixed run hash, 25-row pages and immutable portable replay archive | F07 Shared job registry, automatic persisted run history, command dispatch and integration tests. |
| 4.07 | Site and equipment forms, edit/clone/undo/save/reopen, polygon editing | F08 Shared typed ports and desktop shell, complete keyboard/screen-reader audit. Basic keyboard opening and accessible tables tested. |
| 4.08 | Period and monthly ledgers, comparison, capacity basis, four export types | F09 Shared report acceptance, printable and accessible report review. |
| 4.09 | Local validated plant, module and string IDs, MPPT and meter references | F02 Shared equipment asset contract and catalogue lifecycle. |
| 4.10 | Rectangles, polygons, exclusions, planar polygon setbacks, manual placement, row fill and quantities | F10 Terrain and geometric rack/route placement. Existing pre-inset polygon inputs may need revisiting because the declared setback now also applies to the polygon. |
| 4.11 | Thermal lag, tabulated I-V grid, analytic piecewise MPP and no extrapolation | F11 Independent module curves and fit, physical mass inputs, field thermal restart and IV validation. |
| 4.12 | Sourced user ratings, hot/cold limits with their design temperatures, current and shared AC clipping | F06 Full inverter curves and multiple strings sharing an optimised IV operating point. |
| 4.13 | DC one-way resistance/rise, AC feeder, transformer fraction and idle power | F12 Detailed route-derived lengths, standby/energisation assumptions and validation with storage. |
| 4.14 | Independent weather/load/outage aligned by UTC boundary union, critical priority | F13 Circuit-level allocation and scheduled site outage data, site measurement checks. |
| 4.15 | kW/kVA export constraints, signed meter balance, losses and curtailment | F14 Verified reactive mode and delivery-meter mapping in an accepted network. |
| 4.16 | Typed read-only interval/peak active-injection preview with run ID, UTC duration, preview hash and unverified network labels | F14 Shared exchange, validated network IDs, derived scenarios, stale/failure and bidirectional links after Phase 3 acceptance. |
| 4.17 | Mine comparison report including storage-mode differences and operating points | F14 Attach actual power findings without replacing yield. |
| 4.18 | Horizon and obstruction rays, local units, repeat-correction guard, sun-path plot | F15 Independent survey import, coordinate transforms and measured shadows. |
| 4.19 | Beam sampling at substring centres, ideal bypass and optimiser approximations | F16 Detailed cell/diode topology, unequal wiring references, commercial comparison. |
| 4.20 | pvlib tracker limits and backtracking for regular level rows | F17 Unequal-elevation and terrain-qualified model. Non-level cases rejected. |
| 4.21 | Infinite-row rear model, front/rear ledger, albedo/height controls | F18 Finite edge, rear mismatch and field validation. |
| 4.22 | AC/DC storage equations, SOC, initial-vs-solar origins, conversion losses and energy residuals | F19 Shared contract, durable restart/recovery and equipment-specific cycle limits. |
| 4.23 | Four dispatch strategies, reserves, no export from discharge, backup switch, and an island only while the battery holds energy | F19 Compare WP-3.34 network storage assumptions and validate backup feasibility. |
| 4.24 | Seeded per-string ageing, repeating maintenance and replacements | F20 Warranty/expected-life evidence and battery degradation or replacement model. |
| 4.25 | Explicit joint samples, annual coverage and P50/P90 exceedance check | F21 Source-specific uncertainty calibration, empirical correlations and calibrated lifetime forecasts. |
| 4.26 | User currency, time-of-use, monthly observed peaks, export, discounted replacement cash flows | F22 Actual tariffs, financial suitability, tax/escalation and validation. |
| 4.27 | Isolated loads, fixed-head pump curve, tank and separate water deficit | F23 Variable head/efficiency, real pump curves and calibrated hydraulic evidence. |
| 4.28 | Regulated DC bus, ideal optimiser and monthly sizing distinct from chronology | F16/F23 Converter topology-specific independent qualification. |
| 4.29 | Cooperative runtime batch cancellation, atomic per-job exports, independent failure recovery, strict portable input and replay archive manifests, rights and unknown-field rejection | F24 External formats with explicit mapping/loss ledgers and cancellation granularity inside long vectorised calls. The original input-only format remains supported; replay bundles include a fully verified result. |
| 4.30 | Local test/guard/benchmark evidence and this finding register | F01/F03/F08 and all remaining findings. Repeat on accepted branch, with clean installs, measured field and licensed product references. |

## Reproduction and rollback

Use README commands from the repository root with the pinned project environment. Run the dedicated Python and browser suites, followed by full repository regression after retargeting to an accepted Phase 3 baseline. Reopen the saved project and replay each variant. The local server is loopback-only. Stop it to discard the transient job registry; keep the permitted input project and exported results locally if needed.

The original CC-5 and Phase 3 files remain unchanged. Revert or remove `apps/solar/` in a new commit if rollback is needed. If adopting shared contracts later, first preserve the isolated project/archive readers and document migration differences.

## Model and data evidence

The fictional Copperbelt exercise has no real mine equipment, weather measurements or tariff. All user-supplied quantities require their own evidence. The baseline implementation references the repository's existing CC-5 source register and installed pvlib. The new geometric, ledger and tabulated-curve tests use independent arithmetic and original synthetic values. Timing runs are performance evidence only; no performance budget was agreed.

No real equipment energisation, calibrated hold-out site, licensed product comparison or release accessibility audit has occurred. The model rejects unsupported conditions where known. Screened results must retain this limitation.


## Local commands and observed results

| Check | Result |
| --- | --- |
| Dedicated solar Python suite on 091f5f6 | 55 passed |
| Existing PV + solar Python subset in fresh locked environment | 70 passed |
| Full Python regression on the implementation before adding the two independent archive tests | 1,169 passed, 1 skipped (278.62 s) |
| Playwright Chromium against the fresh locked Python environment | 5 passed |
| Fresh isolated Python environment | Locked uv sync succeeded; solar 55 passed and CLI reproduced identical run ID |
| Repository guards | Text, references and import boundaries pass (rerun after final documentation commit). |
| CLI smoke | Demo CSV/JSON/MD/PDF output, legacy archive and replay, row fill, portable pack and unpack. |

Browser journeys use synthetic inputs, including clone/undo, stale result handling, mobile-width overflow, reports and transfer; invalid string recovery; storage, tracker, bill and pumping; polygon placement and sun path; and tabulated IV including out-of-grid rejection. The current test environment initially lacked Chromium's backing executable. A local Chromium package was installed in a separate scratch directory and the rerun passed. No app dependency changes were needed.

### Annual benchmark

The run IDs and times below belong to method 4.0.5. The figures of 4.1.0 are at the end of this page.

Command is `python -m apps.solar.qualification --minutes 60` or `--minutes 15`. Use separate processes for the peak RSS figures. Linux 6.18.64 x86-64 (glibc 2.41), Python 3.12.16, two strings, AC battery and synthetic fixed daily profile. Compute time includes construction, validation and simulation; export time is CSV encoding. Resource use includes imports and process overhead.

| Resolution | Intervals | Compute s | CSV s | CSV bytes | Peak RSS KiB | Potential AC kWh |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hourly | 8,760 | 0.934 | 0.202 | 2,693,765 | 210,512 | 12,345.9758 |
| 15 min | 35,040 | 2.835 | 0.570 | 10,773,770 | 411,644 | 12,345.9758 |

Both runs had zero critical unmet energy under the fictional dispatch inputs. Agreement is expected for this simple diffuse-only case; neither is a performance certification or a real yield prediction.

- Hourly run ID `70246a7f6e80d024ebca007fe3d98a1183854706ae392872e15c0e5ffb37924e`, canonical series SHA-256 `a8e17346f75ff1516be95c70f7b64b781b49718566202987670cf99ed9ac57cd`.
- Fifteen-minute run ID `5a2b136740cca7d6ebc8d1fb895387be01c45c22e447d487230f5993d11ddf00`, canonical series SHA-256 `9db5caacd8b52eeb98f56c8e90631f11b59c8ae41e5a7d724116bd22692c70f5`.
- Timing is indicative for this fixture. Large row-string products, concurrent runs and report memory need separately agreed budgets before production release.


Clean installation was verified with `UV_PROJECT_ENVIRONMENT=/tmp/quantic-solar-clean-venv uv sync --locked --all-packages`. An offline-only attempt lacked a wheel; the normal locked dependency installation succeeded without lockfile changes. The final solar and existing-PV subset passed in that fresh environment. Full regression used the existing development environment at the tested power baseline. It started before the portable archive module and its two dedicated tests were added; the final fresh 70-test PV subset includes those tests. Full regression on the accepted Phase 3 baseline and other target platforms remains F01.

Pinned runtime observed in the development environment was pvlib 0.16.1, numpy 2.4.6, pandas 2.3.3 and pydantic 2.13.5. No changes outside `apps/solar/` were made relative to the local Phase 3 baseline.

## Follow-up qualification, 30 December 2026

Small commits extend the standalone implementation without altering shared contracts or Phase 3 files.

- F04: optional interval-wide source-declared measured/estimated/synthetic/unknown flags survive the canonical hash, results and exports. Missing or rejected values fail validation. Tests include irregular durations, local midnight, spring-forward and a half-hour offset transition. Independent source quality remains unverified.
- F10: shortest planar footprint-to-boundary distance enforces the user-entered site setback on concave and sloping polygon edges. Row fill uses the polygon bounding box and validates each candidate. Terrain, exclusion buffers and physical rack routing remain separate.
- F07/F24: cooperative runtime cancellation, staged atomic result-directory publication and a portable immutable input/result bundle. The verifier rejects a forged result even with a recomputed manifest hash, using exact model replay. No automatic shared result persistence is claimed.
- F08/F09: keyboard project opening, named progress, live pagination and scoped table headers; one browser test covers the keyboard journey. Full assistive-technology and report audits remain open.
- F14: local typed power preview specifies MW, UTC timestamps, interval duration, net injection and deterministic preview ID. Network labels remain unverified, reactive power is absent, and no network study is executed.

| Check | Result |
| --- | --- |
| Fresh locked install on the Phase 4 branch | Passed |
| Combined existing PV and solar subset before the last three new tests | 78 passed |
| Final dedicated solar tests at local content corresponding to handoff commit | 66 passed |
| Final Chromium browser journeys against fresh locked environment | 6 passed |
| Fresh locked install on separate detached Phase 3 commit `6224907688db7570cb81900ec1f4ee1ef0608937` with only the solar directory overlaid | Passed |
| Dedicated solar tests on that detached preview | 66 passed |
| Text, references, import boundaries and solar Ruff checks | Passed |

The combined preview establishes coexistence on the tested Phase 3 revision, not typed shared-network integration. The full repository suite has not been rerun on that combined revision. The private site, manufacturer and licensed-product references are still required. Existing work-package and release findings remain open until formally accepted; the items above narrow them rather than certify the suite.

## Rework after the review of 30 December 2026 (Claude)

Method 4.1.0. Every run ID changes with it. Old projects still open; new fields have a value that means "not given", and the result says so.

| Finding | Change | How it is checked |
| --- | --- | --- |
| 1. Rows at a fixed tilt did not shade each other | the row model runs for all regular rows. Without row data, or when the pitch differs from the layout, the result says so | shaded part and direct light by hand at three pitches; closer rows never give more |
| 2. `uv run pytest` stopped for the whole repository | `conftest.py` puts the repository root on the import path | full run of the repository |
| 3. Energy with the sun below the horizon | limits of BSRN for each interval; the balance of GHI, DNI and DHI as a notice | wrong time zone found; two real typical years pass without a notice and are refused when moved by one hour |
| 4. Long intervals changed the answer | at most one hour | error of 0.2 % at one hour, table in the learning note |
| 5. Cold voltage without a temperature | design temperatures; colder air stops the study | tests |
| 6. An empty battery formed an island | energy left is needed, with an optional least energy and largest load | tests for both couplings; 400 random days |
| 7. I-V curves stopped at dawn | three named rules for light below the lowest curve | by hand |
| 8. Incidence-angle loss was one constant | physical model for direct light | Snell, Fresnel and Bouguer written out in the test |

Still open from the same review: shared contracts, shared jobs and shell, the power study behind the handoff, and the colours of the page.
These need PR #89 on `main`, or a decision by Peter. No package is accepted by this rework.

| Check | Result |
| --- | --- |
| Solar tests | 88 passed, of them 22 new; 17 of the new ones fail on the code before |
| Browser journeys | 7 passed |
| Whole repository on this branch, `uv run pytest` | 1,204 passed, 1 skipped |
| Whole repository on Phase 3 at `2aa98c8` with `apps/solar` added | 1,723 passed, 25 skipped |
| Hourly benchmark, 4.1.0 | run `7fc1a6ec5d1e`, 12,345.9758 kWh, 0.92 s |
| 15-minute benchmark, 4.1.0 | run `599b47502877`, 12,345.9758 kWh, 2.07 s |

In both benchmark runs critical load is now unmet for 365 h a year. The battery is empty at every outage, and an empty battery no longer forms an island.
