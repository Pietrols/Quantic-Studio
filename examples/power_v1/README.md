# Hypothetical plant on network v1

An authored example, not a real site: a 66 kV supply, two 20 MVA transformers with
tap changers, a split 11 kV board, mill and pump feeders and a 400 V motor control centre.
Each half of the 11 kV board is earthed through an earthing transformer and a 20 ohm resistor.
All fault data are invented round numbers, not data of real equipment.

    uv run qe power loadflow examples/power_v1/network.json --study-command examples/power_v1/loadflow.json --out out
    uv run qe power loadflow examples/power_v1/network.json --study-command examples/power_v1/loadflow.json --scenario T1-out --out out
    uv run qe power contingency examples/power_v1/network.json --study-command examples/power_v1/contingency.json --out out
    uv run qe power shortcircuit examples/power_v1/network.json --study-command examples/power_v1/shortcircuit.json --out out
    uv run qe power shortcircuit examples/power_v1/network.json --study-command examples/power_v1/iec60909.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/motor-starting.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/harmonics.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/protection.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/arc-flash.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/ansi-duty.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/voltage-stability.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/unbalanced.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/optimal-power-flow.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/capacitors.json --out out
    uv run qe power plant examples/power_v1/network.json --study-command examples/power_v1/battery.json --out out

Add `--report-format pdf` for a PDF beside report.md and results.json.
