"""Networks and expected voltages for the recorded demos (WP-3.58), written as JSON for the browser script.

    uv run python apps/web/e2e/demos/prepare.py FOLDER

case9 comes from pandapower, with pandapower's own solution as the reference. The two textbook networks are read from the private
library when QE_REFERENCES is set; the expected values are then the printed ones. Nothing private is written into the repository.
"""
import json
import os
import sys
from pathlib import Path

from qe_power.adapters.pandapower.public_cases import load_reference

ROWS = ("terminals", "lines", "transformers_2w", "external_grids", "synchronous_machines", "loads")
SKIP = {"name", "initial_vm_pu", "initial_va_degree", "v_min_pu", "v_max_pu", "max_current_ka", "p_min_mw", "p_max_mw", "q_min_mvar", "q_max_mvar"}


def demo(title, network, expected):
    """Only what the network needs for a load flow, so that the film shows engineering and not typing."""
    short = {row["id"]: f"B{k}" for k, row in enumerate(network["terminals"], 1)}
    rows = {}
    for kind in ROWS:
        rows[kind] = []
        for k, row in enumerate(network.get(kind, []), 1):
            data = {key: value["terminal"] if isinstance(value, dict) else value for key, value in row.items() if key not in SKIP and value is not None}
            data = {key: short.get(value, value) if isinstance(value, str) else round(value, 6) if isinstance(value, float) else value for key, value in data.items()}
            data["id"] = short.get(row["id"]) or {"lines": "L", "transformers_2w": "T", "external_grids": "Q", "synchronous_machines": "G", "loads": "D"}[kind] + str(k)
            rows[kind].append(data)
    return {"title": title, "frequency_hz": network["grids"][0]["frequency_hz"], "rows": rows, "expected": {short[k]: v for k, v in expected.items()}}


def main(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    case9 = load_reference("case9")
    expected = {row["id"]: [float(value), 5e-5] for row, value in zip(case9.model["terminals"], case9.vm_pu, strict=True)}
    films = {"case9": demo("Nine buses, three generators: the public case9", case9.model, expected)}
    private = Path(os.environ.get("QE_REFERENCES") or "/nowhere") / "fixtures" / "textbook"
    for name, title in (("grainger-9-5", "Grainger, four buses"), ("glover-6-9", "Glover, five buses")):
        if (private / f"{name}.json").is_file():
            fixture = json.loads((private / f"{name}.json").read_text())
            films[f"private-{name}"] = demo(title, fixture["network"], {v["path"][1]: [v["value"], v["half"]] for v in fixture["expected"] if v["path"][0] == "terminals" and v["path"][2] == "vm_pu"})
    for name, film in films.items():
        (folder / f"{name}.json").write_text(json.dumps(film, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
