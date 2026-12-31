# Low pass with instruments

10 kilohm and 10 nanofarad behind a signal generator, with a power meter, an ammeter, a voltmeter, an oscilloscope and a Bode plotter. Every instrument loads the circuit as a real one does. Switch `loading` off in one of them and measure again.

In a terminal:

```
uv run qe circuit run examples/circuit_filter --study transient --out out/filter
uv run qe circuit run examples/circuit_filter --study ac --out out/filter
uv run qe circuit run examples/circuit_filter --study operating_point --out out/filter
```

In the workbench: put this folder into the project folder of the service, choose the project, tab Circuits, page Instruments. Learning note: `docs/learning/circuit/virtual-instruments.md`.
