# Motor-starter scan example

Original hypothetical CC-6 routing fixture, not a manufacturer's controller
program or a real plant simulation. It executes four 100 ms scans over 0.4 s
with a seal-in starter, feedback supervision TON and authored overload process.

- `starter.json`: controller model and Structured Text program.
- `scan.json`: scan request and the pinned local event-file SHA-256.
- `starter-events.json`: deterministic input event series.

Run locally from the repository root:

```sh
uv run qe study run examples/plc/motor_starter --study starter-scan --report-format pdf
```

The report contains scan timing, inputs, outputs, block state, process state and
provenance. No real equipment is controlled.
