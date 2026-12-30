"""Run a JSON list of independent designs. Keep input order and isolate individual errors."""

import argparse
import json
import signal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from .design import Study
from .engine import simulate
from .reports import export
from .specialist import Sizing


class BatchCancelled(Exception):
    """Cooperative cancellation before publishing any result files."""


def batch(values, folder, cancelled=(), should_cancel=lambda index: False):
    if not isinstance(values, list):
        raise TypeError("Expected a list of designs")
    folder.mkdir(parents=True, exist_ok=False)
    log = []
    for index, value in enumerate(values):

        def checkpoint(*_):
            if index in cancelled or should_cancel(index):
                raise BatchCancelled

        try:
            checkpoint()
            study = Study.model_validate(value)
            if not study.resource.redistribute:
                raise ValueError("Resource cannot be packaged")
            result = simulate(study, checkpoint)
            with TemporaryDirectory(dir=folder) as scratch:
                directory = Path(scratch) / "result"
                directory.mkdir()
                for kind in ("json", "csv", "md", "pdf"):
                    checkpoint()
                    (directory / ("report." + kind)).write_bytes(export(result, kind))
                checkpoint()
                directory.rename(folder / str(index))
            log.append(
                {
                    "index": index,
                    "status": "complete",
                    "run_id": result["run_id"],
                    "variant": study.design.variant,
                }
            )
        except BatchCancelled:
            log.append({"index": index, "status": "cancelled"})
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
        interrupted = Event()
        previous = signal.signal(signal.SIGINT, lambda *_: interrupted.set())
        try:
            records = batch(data, args.out, args.cancel, lambda _: interrupted.is_set())
        finally:
            signal.signal(signal.SIGINT, previous)
        print(json.dumps(records))
        raise SystemExit(
            130
            if interrupted.is_set()
            else int(any(r["status"] == "failed" for r in records))
        )
