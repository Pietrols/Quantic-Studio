# Quantic Studio

Quantic Studio is an open engineering platform by Quantic Engineering Limited. Electrical engineering is the first discipline, with focused workbenches sharing project data, units, contracts, reports, and solver adapters.

## Status

Phase 3, power systems: built and under review. Load flow, contingency, short circuit to IEC 60909 and ANSI, motor starting, harmonics, protection,
arc flash, stability, unbalanced and optimal power flow, with a workbench, reports and import from other programs.
[Evidence and open points](docs/release/phase-3-evidence.md), [operating notes](docs/release/operating.md).

## Tests

Run the test suite from the repository root:

```sh
uv sync
uv run pytest
```

## Power workbench

Two terminals, from the repository root:

```sh
uv sync --all-packages
uv run qe-api --project-root examples
```

```sh
pnpm install
pnpm --filter qe-web dev
```

Then open <http://127.0.0.1:5173/power.html>, choose the project `power_v1` and press F10 for a load flow,
or Short circuit for a fault study.
[API reference](docs/api/v1.md), [study cases and scenarios](docs/learning/study-cases-and-scenarios.md),
[sequence networks and faults](docs/learning/sequence-networks-and-faults.md).

License: not yet chosen.
