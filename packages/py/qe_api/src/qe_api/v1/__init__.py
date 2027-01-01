"""API v1: power projects, network v1, study cases, runs and results (WP-3.49)."""
import json
import threading
from typing import Any, Literal

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict
from qe_core.library import libraries, type_for
from qe_core.power import apply_scenario
from qe_core.results import ResultStore, preview_model_update, study_input_hash
from qe_core.studies.plant import SCHEMAS
from qe_power.io import import_network
from qe_power.native.loadflow.register import options_from
from qe_report import PDFRenderError, render_pdf
from qe_report.native import (
    render_contingency,
    render_native_loadflow,
    render_plant_study,
    render_short_circuit,
)

from qe_api.runner import WorkerError

from .automation import register as register_automation
from .circuits import register as register_circuits
from .jobs import ENGINE, Job, Jobs
from .solar import register as register_solar
from .store import (
    ProjectStore,
    StoreError,
    default_command,
    fail,
    study_of,
    validate_document,
)

STUDIES = ("load_flow", "contingency", "short_circuit", *SCHEMAS)
METHODS = ("ac_newton_raphson", "ac_newton_raphson_current", "ac_gauss_seidel", "ac_fast_decoupled_xb", "ac_fast_decoupled_bx", "dc")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewProject(Strict):
    name: str
    frequency_hz: Literal[50, 60]


class ImportFile(Strict):
    name: str
    filename: str
    text: str
    frequency_hz: Literal[50, 60]


class Document(Strict):
    etag: str
    data: Any


class Draft(Strict):
    data: Any


class RunRequest(Strict):
    case_id: str
    command_id: str


def capabilities():
    """What the native engine solves today. Anything else is refused by name when run."""
    rows = []
    for method in METHODS:
        _, refused = options_from(default_command() | {"method": method, "consider_q_limits": False})
        rows.append({"method": method, "engine": None if refused else ENGINE, "reason": refused[0][1] if refused else None})
    return {"load_flow_methods": rows, "studies": list(STUDIES)}


def register(app: FastAPI, root, runner, max_bytes):
    store, jobs, lock = ProjectStore(root, max_bytes), Jobs(runner), threading.RLock()
    app.state.v1_jobs = jobs
    api = APIRouter(prefix="/api/v1")

    @app.exception_handler(StoreError)
    async def store_error(request, exc):
        return JSONResponse({"diagnostics": [d.to_dict() for d in exc.diagnostics]}, status_code=exc.status)

    def pick(studies, kind, identifier):
        row = next((r for r in studies[kind] if r["id"] == identifier), None)
        if row is None:
            raise fail(404, "UNKNOWN_STUDY", f"No such {kind[:-1]}", identifier, "id", kind)
        return row

    def current_hash(documents, case_id, command_id):
        """None when the present inputs cannot be hashed, so stored results count as stale."""
        studies = documents["studies"]["data"]
        case = next((r for r in studies["cases"] if r["id"] == case_id), None)
        command = next((r for r in studies["commands"] if r["id"] == command_id), None)
        if case is None or command is None:
            return None
        try:
            return study_input_hash(documents["network"]["data"], case, command)
        except ValueError:
            return None

    def stored(project, case_id, run_id):
        documents = store.read(project)
        try:
            run = ResultStore(store.folder(project)).get(case_id, run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored run with this id", run_id, "run_id", "run") from exc
        now = current_hash(documents, case_id, run["envelope"]["command_id"])
        run["freshness"] = "current" if now == run["envelope"]["input_hash"] else "stale"
        return documents, run

    @api.get("/capabilities")
    def read_capabilities():
        return capabilities()

    @api.get("/projects")
    def projects():
        return {"projects": store.names()}

    @api.post("/projects", status_code=201)
    def create(body: NewProject):
        with lock:
            store.create(body.name, body.frequency_hz)
        return {"project": body.name}

    @api.get("/libraries")
    def shipped_types(frequency_hz: Literal["50", "60"] = "50"):
        """Shipped equipment types, ready to copy into a project with this grid frequency."""
        hertz = int(frequency_hz)
        return [{**{k: lib[k] for k in ("library_id", "name", "source", "license", "notes")},
                 "types": [{"group": e["group"], "source": e["source"], "note": e["note"], "type": type_for(lib, e, hertz)} for e in lib["types"]]} for lib in libraries().values()]

    @api.post("/imports", status_code=201)
    def import_file(body: ImportFile):
        """A new project from a MATPOWER or PSS/E file. The report names everything assumed, simplified or left out."""
        if len(body.text.encode()) > max_bytes:
            raise fail(413, "INPUT_LIMIT", "The file exceeds the configured size", body.filename, "text", "file")
        store.check_free(body.name)
        outcome = import_network(body.filename, body.text, body.frequency_hz)
        if outcome.value is None:
            raise StoreError(422, outcome.diagnostics)
        with lock:
            store.create(body.name, body.frequency_hz, outcome.value)
        return {"project": body.name, "report": [d.to_dict() for d in outcome.diagnostics]}

    @api.get("/projects/{project}")
    def read(project: str):
        with lock:
            return {"project": project, "documents": store.read(project)}

    @api.put("/projects/{project}/documents/{kind}")
    def save(project: str, kind: str, body: Document):
        with lock:
            return {"etag": store.save(project, kind, body.etag, body.data)}

    @api.post("/projects/{project}/validate/{kind}")
    def validate(project: str, kind: Literal["network", "studies", "diagrams", "solar", "automation", "circuits"], body: Draft):
        """Check an unsaved draft with the same rules as saving. Nothing is written."""
        network = body.data if kind == "network" else store.read(project)["network"]["data"]
        return {"diagnostics": [d.to_dict() for d in validate_document(kind, body.data, network)]}

    @api.post("/projects/{project}/runs", status_code=202)
    def run(project: str, body: RunRequest):
        """Run the saved documents as they are now; later saves do not affect this run."""
        with lock:
            documents, folder = store.read(project), store.folder(project)
        network, studies = documents["network"]["data"], documents["studies"]["data"]
        problems = validate_document("network", network, network) or validate_document("studies", studies, network)
        if problems:
            raise StoreError(422, problems)
        case, command = pick(studies, "cases", body.case_id), pick(studies, "commands", body.command_id)
        _, problems = apply_scenario(network, case["scenario_id"])
        if problems:
            raise StoreError(422, problems)
        job = Job(project, folder, {"network": network, "case": case, "command": command}, documents["network"]["etag"])
        try:
            jobs.start(job)
        except WorkerError as exc:
            raise fail(exc.status, exc.code, exc.message, body.command_id, "execution", "study") from exc
        return {"run_id": job.id, "input_hash": job.envelope["input_hash"]}

    def active(project, run_id):
        job = jobs.get(project, run_id)
        if job is None:
            raise fail(404, "UNKNOWN_RUN", "This run is not active in the server; look in the stored runs", run_id, "run_id", "run")
        return job

    @api.get("/projects/{project}/runs/{run_id}/events")
    def events(project: str, run_id: str):
        def lines():
            for batch in active(project, run_id).stream():
                # A comment line keeps an idle connection open.
                yield "".join(f"data: {json.dumps(e, allow_nan=False)}\n\n" for e in batch) or ": waiting\n\n"

        active(project, run_id)
        return StreamingResponse(lines(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @api.post("/projects/{project}/runs/{run_id}/cancel", status_code=202)
    def cancel(project: str, run_id: str):
        """Acknowledges the request; the finished event confirms that the process has ended."""
        job = active(project, run_id)
        job.cancelled.set()
        return {"run_id": run_id, "already_finished": job.done}

    @api.get("/projects/{project}/cases/{case_id}/runs")
    def runs(project: str, case_id: str):
        documents = store.read(project)
        pick(documents["studies"]["data"], "cases", case_id)
        rows, hashes = ResultStore(store.folder(project)).list(case_id, None), {}
        for row in rows:
            name = row["envelope"]["command_id"]
            if name not in hashes:
                hashes[name] = current_hash(documents, case_id, name)
            row["freshness"] = "current" if hashes[name] == row["envelope"]["input_hash"] else "stale"
        return {"runs": sorted(rows, key=lambda r: r["envelope"]["run_id"], reverse=True)}

    @api.get("/projects/{project}/cases/{case_id}/runs/{run_id}")
    def result(project: str, case_id: str, run_id: str):
        return stored(project, case_id, run_id)[1]

    @api.get("/projects/{project}/cases/{case_id}/runs/{run_id}/report")
    def report(project: str, case_id: str, run_id: str, format: Literal["markdown", "pdf"] = "markdown", allow_stale: bool = False):
        run = stored(project, case_id, run_id)[1]
        if run["result"] is None:
            raise fail(409, "NO_RESULT", "This run has no result to report", run_id, "run_id", "run")
        if run["freshness"] == "stale" and not allow_stale:
            raise fail(409, "STALE_RESULT", "The inputs changed after this run; confirm to export the historical result", run_id, "allow_stale", "run")
        notes = [d for d in run["envelope"]["diagnostics"] if d["code"] != "SOLVER_MESSAGE"]
        value = run["result"]
        if "contingencies" in value:
            text = render_contingency(value, notes)
        elif "study" in value:
            text = render_plant_study(value, notes)
        elif "faults" in value:
            text = render_short_circuit(value, notes)
        else:
            text = render_native_loadflow(value | {"trace": run["trace"]}, notes)
        text = f"{text}\n- Run: {run_id}\n- Study case: {case_id}\n- Result state at export: {run['freshness']}\n"
        name = f'attachment; filename="{project}-{run_id}.{"pdf" if format == "pdf" else "md"}"'
        if format == "markdown":
            return Response(text, media_type="text/markdown", headers={"Content-Disposition": name})
        try:
            return Response(render_pdf(text), media_type="application/pdf", headers={"Content-Disposition": name})
        except PDFRenderError as exc:
            raise fail(500, "REPORT_EXPORT", str(exc), run_id, "format", "run") from exc

    @api.post("/projects/{project}/cases/{case_id}/runs/{run_id}/update-model")
    def update_model(project: str, case_id: str, run_id: str):
        """Preview: solved tap positions and bank steps written into the active scenario. The client saves it after the user agrees."""
        documents, run = stored(project, case_id, run_id)
        studies = documents["studies"]["data"]
        case, command = pick(studies, "cases", case_id), pick(studies, "commands", run["envelope"]["command_id"])
        if study_of(command) != "load_flow" or run["result"] is None:
            raise fail(409, "NO_RESULT", "Only a solved load flow can update the model", run_id, "run_id", "run")
        solved = run["result"]["controls"]
        values = {name: {"tap_position": position} for name, position in solved.get("tap_positions", {}).items() if isinstance(position, int)}
        values |= {name: {"steps_on": steps} for name, steps in solved.get("shunt_steps", {}).items()}
        # The network stores whole steps, so the position of a regulator without steps has no place in it.
        not_stored = [name for name in solved.get("tap_positions", {}) if name not in values]
        try:
            network, diff = preview_model_update(documents["network"]["data"], case, command, run["envelope"], values)
        except ValueError as exc:
            raise fail(409, "UPDATE_REFUSED", str(exc), run_id, "scenario_id", "run") from exc
        return {"network": network, "diff": diff, "not_stored": not_stored}

    register_solar(api, store, jobs, lock)
    register_automation(api, store, jobs, lock)
    register_circuits(api, store, jobs, lock)
    app.include_router(api)
