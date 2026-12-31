# Servo position loop

A motor turns a load to the angle that is asked for. The loop has a gain `K` and speed feedback `Kh`.

Open it in the workbench: put this folder into the project folder of the service, choose the project, tab Circuits, F10.

In a terminal:

```
uv run qe circuit run examples/control_servo --goal position=1 --report-format pdf --out out/servo
```

`--goal position=1` says where the angle goes to. The run ends at 4 s, when it is still at 0.9926, and an overshoot measured from there would be one percent too high.

The model is the one of `examples/circuit/servo-position-loop.json`, with a drawing. Learning note: `docs/learning/circuit/servo-from-sheet-to-record.md`.
