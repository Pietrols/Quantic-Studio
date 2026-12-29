"""Run a JSON list of independent designs. Keep input order and isolate individual errors."""

import argparse
import json
from pathlib import Path

from .design import Study
from .engine import simulate
from .reports import export
from .specialist import Sizing


def batch(values, folder, cancelled=()):
    if not isinstance(values, list):
        raise TypeError("Expected a list of designs")
    folder.mkdir(parents=True, exist_ok=False)
    log = []
    for index, value in enumerate(values):
        if index in cancelled:
            log.append({"index": index, "status": "cancelled"})
            continue
        try:
            study = Study.model_validate(value)
            if not study.resource.redistribute:
                raise ValueError("Resource cannot be packaged")
            result = simulate(study)
            outputs = {
                kind: export(result, kind) for kind in ("json", "csv", "md", "pdf")
            }
            directory = folder / str(index)
            directory.mkdir()
            for name, content in outputs.items():
                (directory / ("report." + name)).write_bytes(content)
            log.append(
                {
                    "index": index,
                    "status": "complete",
                    "run_id": result["run_id"],
                    "variant": study.design.variant,
                }
            )
        except (ValueError, ArithmeticError, OSError, RuntimeError) as exc:
            log.append(
                {"index": index, "status": "failed", "error": str(exc).splitlines()[0]}
            )
    (folder / "manifest.json").write_text(json.dumps(log, indent=2))
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--cancel", type=int, nargs="*", default=[])
    parser.add_argument("--sizing", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.file.read_bytes())
    if args.sizing:
        print(json.dumps(Sizing.model_validate(data).estimate()))
    else:
        if not args.out:
            parser.error("Choose a new output directory with --out")
        records = batch(data, args.out, args.cancel)
        print(json.dumps(records))
        raise SystemExit(int(any(r["status"] == "failed" for r in records)))
