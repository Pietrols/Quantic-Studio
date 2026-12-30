# Phase 3: what is built, and how you can check it

State of the integration branch on 30 December 2026. Prepared for the audits of WP-3.16, WP-3.59, WP-3.26, WP-3.36, WP-3.35 and WP-3.44, which belong to
ChatGPT and Peter. This page is evidence, not an acceptance.

## Run everything

    uv sync --all-packages --locked && uv run pytest
    pnpm install --frozen-lockfile && pnpm --filter qe-web test && pnpm --filter qe-web build
    pnpm --filter qe-web e2e
    pnpm --filter qe-web exec playwright test -c playwright.demos.config.ts
    uv run python tests/benchmarks/baseline.py
    uv run python tools/release/qualify.py
    QE_REFERENCES=<private library> uv run pytest tests/benchmarks/textbook

## M3.1 Load flow

| Package | Strongest evidence |
| --- | --- |
| 3.1, 3.13 core, islands | admittance of five public networks equals pandapower to 1e-12 |
| 3.10, 3.11, 3.17 solvers | `docs/benchmarks/baseline-2026-12.md`: five methods, six public networks and one by hand |
| 3.12 controls | exact taps from the solved state, checked with three solvers; banks, remote voltage, shared slack by hand |
| 3.14, 3.15 contingency | 41 outages equal 41 independent solutions |
| 3.18, 3.49, 3.7 results | every method through the API; stale results marked |
| 3.19 worked examples | two textbook networks, all four AC methods, every printed digit |

## M3.U Workbench

| Package | Strongest evidence |
| --- | --- |
| 3.50 to 3.57 | 22 browser journeys on the real API; together they cover UI-01 to UI-12 |
| 3.58 | film of case9 built by hand; six states at two screen sizes; 200 % zoom with the keyboard alone |
| 3.54 | one shipped cable serves three lines, one edit reaches all three |

## M3.2 Short circuit

| Package | Strongest evidence |
| --- | --- |
| 3.20 all fault types | equal to a network wired conductor by conductor |
| 3.21 IEC 60909 | pandapower to 1e-9; ten busbars of a commercial program (private) equal in all printed digits |
| 3.27 ANSI | hand calculation, separate R and X networks |
| 3.29 worked examples | nine textbook faults, every printed digit; three misprints found and explained |

## M3.3 Plant studies

| Package | Strongest evidence |
| --- | --- |
| 3.22 motor starting | a separate time simulation |
| 3.24 harmonics | closed forms |
| 3.25 protection, arc flash | published curves; ten buses of a commercial program (private): energy within 0.04 % |

## M3.4 Advanced studies

| Package | Strongest evidence |
| --- | --- |
| 3.30 unbalanced | IEEE 4-node feeder, four transformer connections |
| 3.31 stability | equal-area criterion; the plant written a second time; printed eigenvalues (private) |
| 3.32 optimal power flow | pandapower on five networks |
| 3.33 voltage stability | closed solution |
| 3.34 planning | complete enumeration; sums by hand |

## M3.5 Exchange and data

| Package | Strongest evidence |
| --- | --- |
| 3.41, 3.45 import | solved voltages in the files balance in the imported network |
| 3.42 libraries | 233 types, each with table and page or program |
| 3.43 reports | every study in Markdown and PDF |
| 3.61 release | `tools/release/qualify.py` on a clean copy |

## Open, and why

| What | Why | Who |
| --- | --- | --- |
| Audits and acceptance of all milestones | the one who builds does not accept | ChatGPT, Peter |
| WP-3.19 and WP-3.29: fixtures in the private library | the eight files wait in a pull request of the private library; all 23 private tests pass with them | Peter merges |
| WP-3.59: removal of the first power workspace | the new workbench is the start page; the old files go when the audit has passed | ChatGPT |
| WP-3.0: dry run of the worker loop | the work went another way; decide whether it is still wanted | Peter |
| Licence of Quantic Studio | a business decision | Peter |
| Steady-state current near generators, asymmetrical breaking current | IEC 60909-0 is not owned | purchase |
| Arc flash by the edition of 2018 | IEEE 1584 is not owned; every result says that the 2002 method is superseded | purchase |
| Single-phase branches, IEEE 13-node feeder | network v1 has three-phase terminals only | next contract version |
| Earth faults during a swing | needs the sequence networks in the time simulation | later |
| Starting a load flow from an earlier result; current-injection Newton | refused by name today | later |
| Converters and DC in imported files | no model in network v1; named in the report | later |
