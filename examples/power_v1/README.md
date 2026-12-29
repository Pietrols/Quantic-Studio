# Hypothetical plant on network v1

An authored example, not a real site: a 66 kV supply, two 20 MVA transformers with
tap changers, a split 11 kV board, mill and pump feeders and a 400 V motor control centre.

    uv run qe power loadflow examples/power_v1/network.json --study-command examples/power_v1/loadflow.json --out out
    uv run qe power loadflow examples/power_v1/network.json --study-command examples/power_v1/loadflow.json --scenario T1-out --out out
    uv run qe power contingency examples/power_v1/network.json --study-command examples/power_v1/contingency.json --out out

Add `--report-format pdf` for a PDF beside report.md and results.json.
