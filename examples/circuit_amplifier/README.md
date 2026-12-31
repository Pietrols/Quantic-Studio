# Common emitter stage

One transistor amplifies 5 mV about 200 times. Round values to learn with, not the data of a real part.

In a terminal:

```
uv run qe circuit check examples/circuit_amplifier
uv run qe circuit run examples/circuit_amplifier --out out/amplifier --report-format pdf
uv run qe circuit bill examples/circuit_amplifier
```

In the workbench: put this folder into the project folder of the service, choose the project, tab Circuits, F10. Learning note: `docs/learning/circuit/schematic-editor.md`.
