"""Automation studies of a project: check, run, look into the scans, export and calculate again.

automation.json                the model (CC-22) and its studies
results/automation.<study>/    runs of one study, beside the runs of the network
"""
import csv
import io
import json
import re
import sys
from functools import lru_cache
from typing import Any, Literal

from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from qe_core.automation import available_profiles, load_profile, migrate_plc_model
from qe_core.plc_contracts import validate_plc_events, validate_plc_request
from qe_core.results import ResultStore
from qe_plc.debug import debug
from qe_plc.library import control
from qe_plc.run import (
    ENGINE,
    check_document,
    differences,
    input_hash,
    limit_assessment,
    prepare,
    run_study,
)
from qe_plc.st.symbols import symbols
from qe_report import PDFRenderError, render_pdf
from qe_report.plc.automation import render_automation
from qe_report.plc.commissioning import trace_table

from qe_api.runner import WorkerError

from .execute import PROGRESS
from .jobs import Job
from .store import NAME, StoreError, fail, validate_document

MOST_SCANS = 200  # detailed scans in one answer


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Draft(Strict):
    data: Any


class Import(Draft):
    request: Any = None
    events: Any = None


class Start(Strict):
    study_id: str
    etag: str


class Debug(Draft):
    study_id: str
    command: str
    state: str | None = None
    breakpoints: list = []
    forces: list = []
    watch: list = []


def execute(payload):
    """Worker side."""
    def progress(part):
        print(PROGRESS + json.dumps({"done": round(part * 100), "total": 100, "text": "scans"}), file=sys.stderr, flush=True)

    result, trace, notes = run_study(payload["model"], payload["study"], progress)
    notes = [d.to_dict() for d in notes]
    return {"error": True, "diagnostics": notes} if result is None else {"result": result, "trace": trace, "diagnostics": notes}


class AutomationJob(Job):
    study_type, engine, package = "automation.v1", ENGINE, "qe-plc"

    def __init__(self, project, folder, payload, revision, digest):
        self.digest = digest
        super().__init__(project, folder, payload, revision)

    def names(self):
        name = self.payload["study"]["id"]
        return f"automation.{name}", name, self.digest

    def judge(self, envelope, answer):
        # "converged" means for a program that every scan asked for was completed. A program that stopped keeps its scans as evidence.
        whole = answer["result"]["status"] == "complete"
        envelope.update(lifecycle="completed", convergence="converged" if whole else "not_converged", diagnostics=answer["diagnostics"],
                        limit_assessment=limit_assessment(answer["result"]), valid_result=whole, trace_ref=f"{envelope['run_id']}.trace.json")
        return answer["result"], {"input": {"model": self.payload["model"], "study": self.payload["study"]}, **answer["trace"]}


class ReplayJob(AutomationJob):
    """A stored run calculated again from its own copy of the inputs and compared value by value."""

    def __init__(self, *args, stored):
        self.stored = stored
        super().__init__(*args)

    def names(self):
        return "replay.automation", self.payload["study"]["id"], self.digest

    def judge(self, envelope, answer):
        found = differences({k: self.stored[k] for k in ("result", "signals", "scans")}, {"result": answer["result"], **answer["trace"]})
        envelope.update(lifecycle="completed", convergence="converged", diagnostics=answer["diagnostics"], limit_assessment="violated" if found else "passed",
                        valid_result=True, trace_ref=f"{envelope['run_id']}.trace.json")
        return {"same": not found, "differences": found, "run_id": self.stored["run_id"], "same_input": self.digest == self.stored["input_hash"]}, []


def study_name(text):
    """An ID of this contract from one of the old contract: it starts with a letter or digit and holds no other signs."""
    return re.sub(r"[^A-Za-z0-9_.-]", "-", re.sub(r"\A[^A-Za-z0-9]+", "", text))[:100] or "study"


def old_study(model, request, events):
    """The study of a first PLC project (CC-6 request and its input series) as a study of the migrated model, or the reasons why not."""
    problems = validate_plc_request(request, model=model) or validate_plc_events(events, request=request)
    if problems:
        return None, problems
    targets = {b["signal_id"]: b["target"] for b in request["bindings"]}
    rows, before = [], {}
    for sample in sorted(events["samples"], key=lambda s: s["time"]):
        for signal, cell in sample["values"].items():
            if before.get(signal) != cell["value"]:
                before[signal] = cell["value"]
                target = targets[signal]
                rows.append({"time_ms": round(sample["time"] * 1000), "value": cell["value"], **(
                    {"target_id": f"tag:{target['variable']}"} if target["kind"] == "variable" else {"target_id": f"process:{model['process']['process_id']}", "port": target["port"]})})
    run = request["execution"]
    return {"id": study_name(run["study_id"]), "name": run["study_id"][:200], "kind": "scan", "instance_id": f"instance:{model['program']['program_id']}",
            "duration_ms": round(run["stop_time_s"] * 1000), "detail_from_ms": 0, "events": rows}, []


@lru_cache(maxsize=4)
def _read(folder, study, run_id):
    """One stored run. Runs are written once, so a copy in memory cannot become old."""
    return ResultStore(folder).get(f"automation.{study}", run_id, None)


def table(signals):
    """Every change of every signal as CSV, in the order of time."""
    out = io.StringIO()
    lines = csv.writer(out, lineterminator="\n")
    lines.writerow(["time_ms", "signal", "role", "type", "value"])
    rows = [(time, s["name"], s["role"], s["type"], json.dumps(value) if not isinstance(value, str) else value) for s in signals for time, value in s["changes"]]
    lines.writerows(sorted(rows, key=lambda r: r[0]))
    return out.getvalue()


def register(api, store, jobs, lock):
    hashes = {}

    def document(project):
        with lock:
            return store.read(project)["automation"]

    def study(value, identifier):
        rows = value["studies"] if isinstance(value, dict) and isinstance(value.get("studies"), list) else []
        row = next((s for s in rows if isinstance(s, dict) and s.get("id") == identifier), None)
        if row is None:
            raise fail(404, "UNKNOWN_STUDY", "No such automation study", identifier, "study_id", "automation_study")
        return row

    def current_hash(found, identifier):
        """Hash of the study as it is now, or None when it is gone or cannot run any more. Building a program takes time, so it is kept."""
        key = found["etag"], identifier
        if key not in hashes:
            valid = not validate_errors(found["data"])
            row = next((s for s in found["data"]["studies"] if s["id"] == identifier), None) if valid else None
            ready = prepare(found["data"]["model"], row).value if row else None
            if len(hashes) > 200:
                hashes.clear()
            hashes[key] = input_hash(ready["run"]) if ready else None
        return hashes[key]

    def validate_errors(data):
        return [d for d in validate_document("automation", data, None) if d.severity == "error"]

    def stored(project, identifier, run_id):
        found = document(project)  # the run stays readable when its study was deleted or renamed; it is stale then
        try:
            run = _read(str(store.folder(project)), identifier, run_id)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored run with this id", run_id, "run_id", "run") from exc
        return run | {"freshness": "current" if current_hash(found, identifier) == run["envelope"]["input_hash"] else "stale"}

    def solved(project, identifier, run_id):
        run = stored(project, identifier, run_id)
        if run["result"] is None:
            raise fail(409, "NO_RESULT", "This run has no result", run_id, "run_id", "run")
        return run

    def begin(job, identifier):
        try:
            jobs.start(job)
        except WorkerError as exc:
            raise fail(exc.status, exc.code, exc.message, identifier, "execution", "automation_study") from exc
        return {"run_id": job.id, "input_hash": job.envelope["input_hash"]}

    @api.get("/automation/library")
    def library():
        """Function blocks that can be put into a project, as program units."""
        return {"libraries": [control.load()]}

    @api.get("/automation/profiles")
    def profiles():
        """Languages that a controller can use, with their types, functions and function blocks, and what an editor can offer for them."""
        return {"profiles": [{**load_profile(*key), "symbols": symbols(*key)} for key in available_profiles()]}

    @api.post("/projects/{project}/automation/check")
    def check(project: str, body: Draft):
        """A draft, saved or not: its form, every program built and every study prepared. Nothing runs and nothing is written."""
        store.folder(project)
        return {"diagnostics": [d.to_dict() for d in check_document(body.data)]}

    @api.post("/projects/{project}/automation/debug")
    def walk(project: str, body: Debug):
        """One command of a debug session on a draft, saved or not. The session is in the answer (`state`); nothing is kept or written here."""
        store.folder(project)
        problems = validate_errors(body.data)
        if problems:
            raise StoreError(422, problems)
        answer = debug(body.data["model"], study(body.data, body.study_id), body.state, body.command, body.breakpoints, body.forces, body.watch)
        if answer.value is None:
            raise StoreError(422, answer.diagnostics)
        return answer.value

    @api.post("/projects/{project}/automation/import")
    def import_model(project: str, body: Import):
        """A controller of the first PLC workspace (CC-6) as a model, with its study when request and events are given. Nothing is saved; the user looks at it first."""
        store.folder(project)
        outcome = migrate_plc_model(body.data)
        if outcome.value is None:
            raise StoreError(422, outcome.diagnostics)
        studies = []
        if body.request is not None and body.events is not None:
            row, problems = old_study(body.data, body.request, body.events)
            if problems:
                raise StoreError(422, problems)
            studies.append(row)
        return {"model": outcome.value, "studies": studies, "diagnostics": [d.to_dict() for d in outcome.diagnostics]}

    @api.post("/projects/{project}/automation/runs", status_code=202)
    def start(project: str, body: Start):
        """Runs a saved study. The etag says which version the user sees; an older one is refused before any engine starts."""
        found = document(project)
        if found["etag"] != body.etag:
            raise fail(409, "STALE_REVISION", "automation.json changed since it was opened; load it again and look at the study before it runs", body.study_id, "etag", "automation_study")
        problems = validate_errors(found["data"])
        if problems:
            raise StoreError(422, problems)
        row = study(found["data"], body.study_id)
        ready = prepare(found["data"]["model"], row)
        if ready.value is None:
            raise StoreError(422, ready.diagnostics)
        return begin(AutomationJob(project, store.folder(project), {"model": found["data"]["model"], "study": row}, found["etag"], input_hash(ready.value["run"])), body.study_id)

    @api.get("/projects/{project}/automation/studies/{identifier}/runs")
    def runs(project: str, identifier: str):
        found = document(project)
        rows = ResultStore(store.folder(project)).list(f"automation.{identifier}", current_hash(found, identifier)) if NAME.fullmatch(identifier) else []
        if not rows:
            study(found["data"], identifier)
        return {"runs": sorted(rows, key=lambda r: r["envelope"]["run_id"], reverse=True)}

    @api.get("/projects/{project}/automation/studies/{identifier}/runs/{run_id}")
    def result(project: str, identifier: str, run_id: str):
        """Envelope, result and signals. The scans have an address of their own, because there can be many."""
        run = stored(project, identifier, run_id)
        value = run["result"] and {**run["result"], "signals": run["trace"]["signals"]}
        return {"envelope": run["envelope"], "result": value, "freshness": run["freshness"]}

    @api.get("/projects/{project}/automation/studies/{identifier}/runs/{run_id}/scans")
    def scans(project: str, identifier: str, run_id: str, first: int = 0, count: int = 20):
        """Detailed scans from scan number `first`, at most 200 at a time."""
        kept = solved(project, identifier, run_id)["trace"]["scans"]
        if first < 0 or count < 1:
            raise fail(422, "PAGE_RANGE", "first starts at 0 and count at 1", run_id, "first" if first < 0 else "count", "run")
        start = kept[0]["scan"] if kept else 0
        at = max(0, first - start)
        page = kept[at:at + min(count, MOST_SCANS)]
        return {"kept_from": start if kept else None, "kept": len(kept), "scans": page, "next": page[-1]["scan"] + 1 if page and at + len(page) < len(kept) else None}

    @api.get("/projects/{project}/automation/studies/{identifier}/runs/{run_id}/export")
    def export(project: str, identifier: str, run_id: str, format: Literal["markdown", "pdf", "csv", "trace", "json"] = "pdf", allow_stale: bool = False):
        """Report, every change of a signal as a row (csv), one column for each signal (trace), or the whole stored run with its inputs."""
        run = solved(project, identifier, run_id)
        if run["freshness"] == "stale" and not allow_stale:
            raise fail(409, "STALE_RESULT", "The inputs changed after this run; confirm to export the historical result", run_id, "allow_stale", "run")
        head = {"Content-Disposition": f'attachment; filename="{project}-{identifier}-{run_id}.{ {"markdown": "md", "trace": "trace.csv"}.get(format, format)}"'}
        if format == "csv":
            return Response(table(run["trace"]["signals"]), media_type="text/csv", headers=head)
        if format == "trace":
            return Response(trace_table(run["trace"]), media_type="text/csv", headers=head)
        if format == "json":
            return Response(json.dumps({k: run[k] for k in ("envelope", "result", "trace")}, allow_nan=False), media_type="application/json", headers=head)
        text = render_automation(run["result"], run["trace"], run["envelope"], run["freshness"])
        if format == "markdown":
            return Response(text, media_type="text/markdown", headers=head)
        try:
            return Response(render_pdf(text), media_type="application/pdf", headers=head)
        except PDFRenderError as exc:
            raise fail(500, "REPORT_EXPORT", str(exc), run_id, "format", "run") from exc

    @api.post("/projects/{project}/automation/studies/{identifier}/runs/{run_id}/replay", status_code=202)
    def replay(project: str, identifier: str, run_id: str):
        """Calculates a stored run again from the inputs stored with it and compares every value. The project is not touched."""
        run = solved(project, identifier, run_id)
        inputs = run["trace"]["input"]
        ready = prepare(inputs["model"], inputs["study"])
        if ready.value is None:
            raise StoreError(422, ready.diagnostics)
        job = ReplayJob(project, store.folder(project), inputs, run["envelope"]["model_revision"], input_hash(ready.value["run"]),
                        stored={"run_id": run_id, "input_hash": run["envelope"]["input_hash"], "result": run["result"], "signals": run["trace"]["signals"], "scans": run["trace"]["scans"]})
        return begin(job, identifier)

    @api.get("/projects/{project}/automation/replay/{run_id}")
    def replayed(project: str, run_id: str):
        try:
            found = ResultStore(store.folder(project)).get("replay.automation", run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored check with this id", run_id, "run_id", "run") from exc
        return {"envelope": found["envelope"], "result": found["result"]}
