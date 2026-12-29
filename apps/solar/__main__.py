import argparse
import json
from pathlib import Path

from .design import Study
from .engine import simulate
from .reports import export

parser = argparse.ArgumentParser(description="Offline solar comparison workspace")
parser.add_argument("study", type=Path, nargs="?")
parser.add_argument("--out", type=Path)
parser.add_argument("--variant", help="Select a variant ID from a saved workspace")
args = parser.parse_args()
if args.study:
    if not args.out:
        parser.error("--out is required for a file study")
    data = json.loads(args.study.read_bytes())
    choices = [
        Study.model_validate(item)
        for item in (data if isinstance(data, list) else [data])
    ]
    matches = [
        s for s in choices if args.variant is None or s.design.variant == args.variant
    ]
    if len(matches) != 1:
        parser.error(
            "Select one --variant from " + ", ".join(s.design.variant for s in choices)
        )
    study = matches[0]
    run = simulate(study)
    files = {kind: export(run, kind) for kind in ("json", "csv", "md", "pdf")}
    directory = args.out / run["run_id"]
    directory.mkdir(parents=True, exist_ok=False)
    for kind, data in files.items():
        (directory / ("report." + kind)).write_bytes(data)
    print(directory)
else:
    import uvicorn

    uvicorn.run("apps.solar.server:app", host="127.0.0.1", port=8766)
