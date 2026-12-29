import argparse
from pathlib import Path

from .design import Study
from .engine import simulate
from .reports import export

parser = argparse.ArgumentParser(description="Offline solar comparison workspace")
parser.add_argument("study", type=Path, nargs="?")
parser.add_argument("--out", type=Path)
args = parser.parse_args()
if args.study:
    if not args.out:
        parser.error("--out is required for a file study")
    study = Study.model_validate_json(args.study.read_bytes())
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
