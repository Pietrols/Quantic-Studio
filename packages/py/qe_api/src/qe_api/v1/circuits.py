"""Circuits of a project: catalogue, check, runs and their waveforms (WP-6.04).

circuits.json                          models and drawings (CC-24), see qe_circuit.project
results/circuit.<id>/<run>.json        envelope and result of a run, <run>.trace.json its inputs
results/circuit.<id>/<run>.waves/      its waveforms: raw values in chunks, with a header
"""
import csv
import io
import json
import math
import shutil
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict
from qe_circuit.catalogue import catalogue
from qe_circuit.project import (
    ENGINE,
    IDENTITY,
    CircuitError,
    WaveformError,
    bill_of_materials,
    check_document,
    differences,
    element_ports,
    find,
    input_hash,
    parse_goals,
    readings,
    record,
    refusals,
    rows,
    run_circuit,
    validate_document,
    view,
)
from qe_circuit.rules import bill_csv
from qe_circuit.waveforms import WaveformReader
from qe_core.results import ResultStore
from qe_report import PDFRenderError
from qe_report.circuit import render_circuit_page, render_circuit_report

from qe_api.runner import WorkerError

from .execute import PROGRESS
from .jobs import Job
from .store import StoreError, fail

MOST_ROWS, MOST_POINTS, MOST_SIGNALS = 20_000, 5_000, 50
PENDING = ".pending-"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Draft(Strict):
    data: Any


class Start(Strict):
    circuit_id: str
    etag: str
    study: Literal["transient", "operating_point", "ac"] = "transient"


class Elements(Strict):
    model: dict[str, Any]
    elements: list[dict[str, Any]] = []


def execute(payload):
    """Worker side. It writes the waveforms into the folder that the server made for this run, and nothing else."""
    last = -1

    def report(part):
        """Passes a percentage on once. The engine reports every few hundred steps, and the server ends a worker that writes too much."""
        nonlocal last
        if (done := round(part * 100)) > last:
            last = done
            print(PROGRESS + json.dumps({"done": done, "total": 100, "text": "simulated time"}), file=sys.stderr, flush=True)

    result = run_circuit(payload["model"], payload["folder"], seconds=payload["seconds"], report=report, study=payload["study"])
    return {"result": result, "diagnostics": result["diagnostics"]}


def inside(project, case):
    """Refuses a folder of results that leads out of the project. Nothing in it may be listed, deleted, written or read before this."""
    if case.parent.is_symlink() or case.is_symlink():
        raise fail(422, "PROJECT_PATH", "Result folders must not be symlinks", project, "results")


class CircuitJob(Job):
    study_type, engine, package = "circuit.v1", ENGINE, "qe-circuit"
    parts = 5  # a simulation may take ten minutes where a power study gets two

    def __init__(self, project, folder, payload, revision, seconds):
        super().__init__(project, folder, payload, revision)
        # A run ends by itself, with what it has, a little before the server would stop it.
        self.case = Path(folder) / "results" / self.envelope["study_case_id"]
        self.pending = self.case / f"{PENDING}{self.id}"
        self.payload = payload | {"folder": str(self.pending), "seconds": max(1.0, seconds * self.parts - 10)}

    def names(self):
        name = self.payload["model"]["model_id"]
        return f"circuit.{name}", self.payload["study"], input_hash(self.payload["model"])

    def open(self, known):
        """Makes the folder of this run, and removes those of runs that ended with the server: `known` tells whether a job still has them."""
        inside(self.project, self.case)
        for folder in self.case.glob(f"{PENDING}*"):
            if not folder.is_symlink() and not known(folder.name.removeprefix(PENDING)):
                shutil.rmtree(folder, ignore_errors=True)
        self.pending.mkdir(parents=True)

    def judge(self, envelope, answer):
        result = answer["result"]
        whole = result["status"] == "complete"
        envelope.update(lifecycle="completed", convergence="converged" if whole else "not_converged", diagnostics=answer["diagnostics"], valid_result=whole, trace_ref=f"{envelope['run_id']}.trace.json")
        if result["waveforms"] and any(self.pending.iterdir()):
            self.pending.rename(self.waves)
        return result, {"input": {"model": self.payload["model"]}}

    @property
    def waves(self):
        return self.case / f"{self.id}.waves"

    def close(self, stored):
        """Waveforms without a stored result belong to nobody."""
        shutil.rmtree(self.pending, ignore_errors=True)
        if not stored:
            shutil.rmtree(self.waves, ignore_errors=True)


class ReplayJob(CircuitJob):
    """A stored run calculated again from its own copy of the model, compared number by number."""

    def __init__(self, *args, stored):
        self.stored = stored
        super().__init__(*args)

    def names(self):
        return "replay.circuit", self.payload["model"]["model_id"], input_hash(self.payload["model"])

    def judge(self, envelope, answer):
        try:
            found = differences(self.stored["waves"], self.pending)
        except WaveformError as exc:
            found = [{"where": "waveforms", "stored": str(exc), "now": None}]
        if answer["result"]["status"] != self.stored["status"]:
            found.insert(0, {"where": "status", "stored": self.stored["status"], "now": answer["result"]["status"]})
        envelope.update(lifecycle="completed", convergence="converged", diagnostics=answer["diagnostics"], limit_assessment="violated" if found else "passed", valid_result=True,
                        trace_ref=f"{envelope['run_id']}.trace.json")
        return {"same": not found, "differences": found, "run_id": self.stored["run_id"]}, []


@lru_cache(maxsize=8)
def _read(folder, circuit, run_id):
    """One stored run. Runs are written once, so a copy in memory cannot become old."""
    return ResultStore(folder).get(f"circuit.{circuit}", run_id, None)


def table(folder, labels):
    """The raw values as CSV, chunk by chunk."""
    reader = WaveformReader(Path(folder) / "waveforms")
    columns = [reader.column(name) for name in labels]
    reader.check()                # once a download has begun, a fault can no longer be told
    units = {s["label"]: s.get("unit", "1") for s in reader.header["signals"]}

    def text(lines):
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows(lines)
        return out.getvalue()

    yield text([["t in s", *(f"{n} in {units[n]}" if units[n] != "1" else n for n in labels)]])
    for k in range(len(reader.header["chunks"])):
        yield text([[repr(float(r[0])), *(repr(float(r[c])) for c in columns)] for r in reader.chunk(k)])


def register(api, store, jobs, lock):
    def document(project):
        with lock:
            return store.read(project)["circuits"]

    def circuit(found, identifier):
        row = None if validate_document(found["data"]) else find(found["data"], identifier)
        if row is None:
            raise fail(404, "UNKNOWN_CIRCUIT", "No such circuit in the saved project", identifier, "circuit_id", "circuit")
        return row

    def current_hash(found, identifier):
        """Fingerprint of the circuit as it is now, or None when it is gone."""
        row = None if validate_document(found["data"]) else find(found["data"], identifier)
        return row and input_hash(row["model"])

    def stored(project, identifier, run_id):
        found = document(project)          # a run stays readable when its circuit was deleted; it is stale then
        try:
            run = _read(str(store.folder(project)), identifier, run_id)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored run with this id", run_id, "run_id", "run") from exc
        return run | {"freshness": "current" if current_hash(found, identifier) == run["envelope"]["input_hash"] else "stale"}

    def waves(project, identifier, run_id):
        run = stored(project, identifier, run_id)
        folder = store.folder(project) / "results" / f"circuit.{identifier}" / f"{run_id}.waves"
        inside(project, folder.parent)
        if run["result"] is None or not run["result"]["waveforms"] or folder.is_symlink() or not folder.is_dir():
            raise fail(409, "NO_WAVEFORMS", "This run has no waveforms", run_id, "run_id", "run")
        return folder

    def reading(function, run_id, *args):
        try:
            return function(*args)
        except WaveformError as exc:
            raise fail(409, "WAVEFORM_FILE", str(exc), run_id, "signal", "run") from exc

    def begin(job, identifier):
        job.open(lambda run_id: jobs.get(job.project, run_id) is not None)
        try:
            jobs.start(job)
        except WorkerError as exc:
            job.close(False)
            raise fail(exc.status, exc.code, exc.message, identifier, "execution", "circuit") from exc
        return {"run_id": job.id, "input_hash": job.envelope["input_hash"]}

    @api.get("/circuits/elements")
    def elements():
        """Every element that a drawing can hold, with ports, fields, units and limits."""
        return {"elements": catalogue()}

    @api.post("/circuits/ports")
    def ports(body: Elements):
        """Ports of elements with the given fields. The number of inputs of a sum, for example, follows from its signs."""
        out = []
        for element in body.elements:
            try:
                out.append(element_ports(element, body.model))
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                raise fail(422, getattr(exc, "code", "ELEMENT"), str(exc), str(element.get("id", "$")), getattr(exc, "field", "type"), "elements") from exc
        return {"ports": out}

    @api.post("/projects/{project}/circuits/check")
    def check(project: str, body: Draft):
        """A draft, saved or not: its form, and every circuit compiled. Nothing runs and nothing is written."""
        store.folder(project)
        circuits, problems = check_document(body.data)
        return {"circuits": [c | {"diagnostics": [d.to_dict() for d in c["diagnostics"]]} for c in circuits], "diagnostics": [d.to_dict() for d in problems]}

    @api.post("/circuits/bill")
    def parts(body: Elements, format: Literal["json", "csv"] = "json"):
        """Bill of materials of a model, saved or not. Equal parts are one row."""
        try:
            found = bill_of_materials(body.model)
        except CircuitError as exc:
            raise StoreError(422, exc.diagnostics if hasattr(exc, "diagnostics") else [exc.diagnostic()]) from exc
        return Response(bill_csv(found), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{body.model["model_id"]}-parts.csv"'}) if format == "csv" else {"parts": found}

    @api.post("/projects/{project}/circuits/runs", status_code=202)
    def start(project: str, body: Start):
        """Runs a saved circuit: over time, at rest, or over frequency with its Bode plotters. The etag says which version the user sees; an older one is refused before any engine starts."""
        found = document(project)
        if found["etag"] != body.etag:
            raise fail(409, "STALE_REVISION", "circuits.json changed since it was opened; load it again and look at the circuit before it runs", body.circuit_id, "etag", "circuit")
        problems = validate_document(found["data"])
        if problems:
            raise StoreError(422, problems)
        model = circuit(found, body.circuit_id)["model"]
        problems = refusals(model)
        if problems:
            raise StoreError(422, problems)
        return begin(CircuitJob(project, store.folder(project), {"model": model, "study": body.study}, found["etag"], jobs.runner.timeout_s), body.circuit_id)

    @api.get("/projects/{project}/circuits/{identifier}/runs")
    def runs(project: str, identifier: str):
        found = document(project)
        rows_ = ResultStore(store.folder(project)).list(f"circuit.{identifier}", current_hash(found, identifier)) if IDENTITY.fullmatch(identifier) else []
        if not rows_:
            circuit(found, identifier)
        return {"runs": sorted(rows_, key=lambda r: r["envelope"]["run_id"], reverse=True)}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}")
    def result(project: str, identifier: str, run_id: str):
        """Envelope and result, with the list of signals. The values have addresses of their own, because there can be millions."""
        run = stored(project, identifier, run_id)
        header = None
        if run["result"] and run["result"]["waveforms"]:
            full = reading(WaveformReader, run_id, waves(project, identifier, run_id) / "waveforms").header
            chunks = full["chunks"]
            header = {"signals": full["signals"], "rows": full["rows"], "status": full["status"], "start_s": chunks[0]["start_s"] if chunks else None, "stop_s": chunks[-1]["stop_s"] if chunks else None}
        return {"envelope": run["envelope"], "result": run["result"], "waveforms": header, "freshness": run["freshness"]}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/model")
    def model_of(project: str, identifier: str, run_id: str):
        """The model that this run calculated, as it was then."""
        trace = stored(project, identifier, run_id)["trace"]
        if not (isinstance(trace, dict) and "input" in trace):
            raise fail(409, "NO_MODEL", "This run was cancelled or its worker stopped, so no model was stored with it", run_id, "run_id", "run")
        return {"model": trace["input"]["model"]}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/view")
    def look(project: str, identifier: str, run_id: str, signal: list[str] = Query(), points: int = 1000, start_s: float | None = None, stop_s: float | None = None):
        """Signals for a screen: the least and the greatest value of each group of rows, so no spike is hidden at any zoom."""
        if not 2 <= points <= MOST_POINTS or len(signal) > MOST_SIGNALS:
            raise fail(422, "PAGE_RANGE", f"Ask for 2 to {MOST_POINTS} points of at most {MOST_SIGNALS} signals", run_id, "points", "run")
        if any(v is not None and not math.isfinite(v) for v in (start_s, stop_s)):
            raise fail(422, "PAGE_RANGE", "Times are finite numbers", run_id, "start_s", "run")
        return {"signals": reading(view, run_id, waves(project, identifier, run_id), signal, points, start_s, stop_s)}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/readings")
    def read(project: str, identifier: str, run_id: str, signal: list[str] = Query(), start_s: float | None = None, stop_s: float | None = None, band: float = 0.02, final: float | None = None,
             at: list[float] = Query(default=[])):
        """Least, greatest, mean, effective and final value, the figures of a step response, and the values at the times `at`: all from the raw values."""
        if len(signal) > MOST_SIGNALS or len(at) > MOST_SIGNALS:
            raise fail(422, "PAGE_RANGE", f"Ask for at most {MOST_SIGNALS} signals and times", run_id, "signal", "run")
        if not 0 < band < 1 or any(v is not None and not math.isfinite(v) for v in (start_s, stop_s, final, *at)):
            raise fail(422, "PAGE_RANGE", "The band is a part between 0 and 1, and times and the final value are finite", run_id, "band", "run")
        return {"signals": reading(readings, run_id, waves(project, identifier, run_id), signal, start_s, stop_s, band, final, tuple(at))}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/rows")
    def page(project: str, identifier: str, run_id: str, first: int = 0, count: int = 1000):
        """Raw values from row `first` on, exactly as the solver recorded them: time, then the signals in their order."""
        if first < 0 or not 1 <= count <= MOST_ROWS:
            raise fail(422, "PAGE_RANGE", f"first starts at 0, and count is 1 to {MOST_ROWS}", run_id, "first" if first < 0 else "count", "run")
        found, total = reading(rows, run_id, waves(project, identifier, run_id), first, count)
        return {"rows": found, "total": total, "next": first + len(found) if first + len(found) < total else None}

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/csv")
    def export(project: str, identifier: str, run_id: str, signal: list[str] | None = Query(default=None), allow_stale: bool = False):
        """All raw values of all or the chosen signals."""
        folder = waves(project, identifier, run_id)
        if stored(project, identifier, run_id)["freshness"] == "stale" and not allow_stale:
            raise fail(409, "STALE_RESULT", "The circuit changed after this run; confirm to export the historical result", run_id, "allow_stale", "run")
        lines = table(folder, signal or reading(WaveformReader, run_id, folder / "waveforms").labels)
        head = reading(next, run_id, lines)          # a wrong name or a damaged file is told before the download begins

        def body():
            yield head
            yield from lines
        return StreamingResponse(body(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{project}-{identifier}-{run_id}.csv"'})

    @api.get("/projects/{project}/circuits/{identifier}/runs/{run_id}/report")
    def report(project: str, identifier: str, run_id: str, format: Literal["pdf", "markdown"] = "pdf", goal: list[str] = Query(default=[]), band: float = 0.02, allow_stale: bool = False):
        """One page as PDF, or everything as Markdown. `goal` is SIGNAL=VALUE for a signal that is not at rest when the run ends."""
        run, folder = stored(project, identifier, run_id), waves(project, identifier, run_id)
        if run["freshness"] == "stale" and not allow_stale:
            raise fail(409, "STALE_RESULT", "The circuit changed after this run; confirm to export the historical result", run_id, "allow_stale", "run")
        try:
            goals = parse_goals(goal)
        except ValueError as exc:
            raise fail(422, "GOAL", str(exc), run_id, "goal", "run") from exc
        if not 0 < band < 1:
            raise fail(422, "PAGE_RANGE", "The band is a part between 0 and 1", run_id, "band", "run")
        model = run["trace"]["input"]["model"]
        shown = model, run["result"], run["envelope"], reading(record, run_id, model, run["result"], folder, goals, band), run["freshness"]
        name = f'attachment; filename="{project}-{identifier}-{run_id}.{"pdf" if format == "pdf" else "md"}"'
        try:
            if format == "pdf":
                return Response(render_circuit_page(*shown), media_type="application/pdf", headers={"Content-Disposition": name})
        except PDFRenderError as exc:
            raise fail(422, "REPORT_EXPORT", str(exc), run_id, "format", "run") from exc
        return Response(render_circuit_report(*shown), media_type="text/markdown", headers={"Content-Disposition": name})

    @api.post("/projects/{project}/circuits/{identifier}/runs/{run_id}/replay", status_code=202)
    def replay(project: str, identifier: str, run_id: str):
        """Calculates a stored run again from the model stored with it and compares every number. The project is not touched."""
        run, folder = stored(project, identifier, run_id), waves(project, identifier, run_id)
        model = run["trace"]["input"]["model"]
        problems = refusals(model)
        if problems:
            raise StoreError(422, problems)
        job = ReplayJob(project, store.folder(project), {"model": model, "study": "transient"}, run["envelope"]["model_revision"], jobs.runner.timeout_s, stored={"run_id": run_id, "waves": folder, "status": run["result"]["status"]})
        return begin(job, identifier)

    @api.get("/projects/{project}/circuits/replay/{run_id}")
    def replayed(project: str, run_id: str):
        try:
            found = ResultStore(store.folder(project)).get("replay.circuit", run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored check with this id", run_id, "run_id", "run") from exc
        return {"envelope": found["envelope"], "result": found["result"]}


__all__ = ["CircuitJob", "execute", "register"]
