"""Local project/study service, confined to one configured project root."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from qe_core import load_project
from qe_core.multidomain import POWER_IDS
from qe_core.project import safe_path, validate_network
from qe_core.validation import diagnostic
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .handlers import elements, handler, validate_context, validate_model
from .inputs import InputError, check_project, context
from .runner import Runner, WorkerError
from .v1 import register as register_v1

SOLAR_BYTES = 24_000_000


class EventRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_ms: StrictInt = Field(ge=0, le=2**53-1)
    values: dict[str, StrictBool] = Field(max_length=512)


class RunRequest(BaseModel):
    event_preview: list[EventRow] | None = Field(default=None, min_length=1, max_length=4096)
    model_config = ConfigDict(extra="forbid")
    project_path: str
    study_id: str
    solver: str | None = None
    report_format: Literal["markdown", "pdf"] = "markdown"


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_path: str
    model_id: str
    etag: str
    data: dict[str, Any]


class ApiError(Exception):
    def __init__(self, status, diagnostics):
        self.status, self.diagnostics = status, diagnostics


def error(
    code, message, status=422, kind="project", identifier="request", field="input"
):
    return ApiError(
        status, [diagnostic(code, message, kind, identifier, field).to_dict()]
    )


def create_app(
    project_root: str | Path,
    *,
    runner=None,
    max_file_bytes=2_000_000,
    max_buses=2000,
    max_iterations=1000,
    allowed_origins=None,
    max_data_bytes=4_000_000,
):
    root = Path(project_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Project root must be a directory")
    engine = runner or Runner()
    save_lock = threading.RLock()
    origins = allowed_origins or [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8765",
        "http://localhost:8765",
    ]
    app = FastAPI(title="Quantic Studio project API", version="0.1.0")
    app.state.project_root = root
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def request_boundary(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in origins:
            return JSONResponse(
                {
                    "diagnostics": [
                        diagnostic(
                            "ORIGIN_DENIED",
                            "Browser origin is not allowed",
                            "request",
                            "http",
                            "origin",
                        ).to_dict()
                    ]
                },
                status_code=403,
            )
        # Bound the body before Pydantic parses it; ASGI chunked bodies are bounded too.
        if request.method in ("POST", "PUT"):
            body = bytearray()
            # A year of weather, a CAD drawing and an archive are larger than any other request. Only the solar addresses take that much.
            solar = request.url.path.startswith("/api/v1/solar/") or (request.url.path.startswith("/api/v1/projects/") and "/solar/" in request.url.path)
            limit = max(max_file_bytes, SOLAR_BYTES) if solar else max_file_bytes
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > limit:
                    return JSONResponse(
                        {
                            "diagnostics": [
                                diagnostic(
                                    "INPUT_LIMIT",
                                    "Request body exceeds configured size",
                                    "request",
                                    "http",
                                    "body",
                                ).to_dict()
                            ]
                        },
                        status_code=413,
                    )
            request._body = bytes(body)
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(request, exc):
        return JSONResponse({"diagnostics": exc.diagnostics}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def request_error(request, exc):
        return JSONResponse(
            {
                "diagnostics": [
                    diagnostic(
                        "REQUEST_INVALID",
                        e["msg"],
                        "request",
                        "http",
                        ".".join(str(x) for x in e["loc"]),
                    ).to_dict()
                    for e in exc.errors()
                ]
            },
            status_code=422,
        )

    def folder(name):
        try:
            path = safe_path(root, name)
            if not path.is_dir():
                raise error("PROJECT_NOT_FOUND", "Project folder does not exist", 404)
            check_project(path, max_file_bytes, max_data_bytes)
            return path
        except InputError as exc:
            raise error(
                exc.code, str(exc), 413 if exc.code == "INPUT_LIMIT" else 422
            ) from exc
        except (OSError, ValueError) as exc:
            raise error(
                "PROJECT_PATH", "Path must remain inside the configured root", 422
            ) from exc

    def project(name):
        path = folder(name)
        outcome = load_project(path)
        if not outcome.ok:
            raise ApiError(422, [d.to_dict() for d in outcome.diagnostics])
        for model in outcome.value.models:
            if (
                model.model_type == "power.network"
                and len(model.data["buses"]) > max_buses
            ):
                raise error(
                    "INPUT_LIMIT", "Power model exceeds configured bus count", 413
                )
        return path, outcome.value, [d.to_dict() for d in outcome.diagnostics]

    def selected_model(value, mid):
        try:
            return value.model(mid)
        except KeyError as exc:
            raise error(
                "UNKNOWN_MODEL", "Model does not exist", 404, "model", mid, "model_id"
            ) from exc

    @app.get("/health")
    def health():
        return {"status": "ok", "report_formats": ["markdown", "pdf"]}

    @app.get("/api/projects")
    def projects():
        candidates = ["."] if (root / "manifest.json").is_file() else []
        candidates += [
            p.relative_to(root).as_posix()
            for p in sorted(root.iterdir())
            if p.is_dir()
            and (p / "manifest.json").is_file()
            and p.resolve().is_relative_to(root)
        ]
        return {"projects": candidates}

    @app.get("/api/project")
    def read_project(project_path: str):
        _, value, notes = project(project_path)
        return {
            "name": value.name,
            "models": [
                {"model_id": m.model_id, "model_type": m.model_type, "file": m.file}
                for m in value.models
            ],
            "studies": [
                {
                    "study_id": s.study_id,
                    "study_type": s.study_type,
                    "model_id": s.model_id,
                }
                for s in value.studies
            ],
            "assets": value.assets,
            "diagnostics": notes,
        }

    @app.get("/api/model")
    def read_model(project_path: str, model_id: str):
        path, value, notes = project(project_path)
        model = selected_model(value, model_id)
        raw = safe_path(path, model.file).read_bytes()
        if json.loads(raw) != model.data:
            raise error("EDIT_CONFLICT", "Model changed while opening; reload", 409)
        etag = hashlib.sha256(raw).hexdigest()
        return {
            "model_id": model.model_id,
            "model_type": model.model_type,
            "data": model.data,
            "etag": etag,
            "diagnostics": notes,
        }

    @app.post("/api/model/save")
    def save_model(body: SaveRequest):
        with save_lock:
            path, value, _ = project(body.project_path)
            model = selected_model(value, body.model_id)
            suite = (
                model.model_type in ("pv.site", "automation.plc")
                and model.data.get("schema_version") == "0.1.0"
            )
            if model.model_type != "power.network" and not suite:
                raise error(
                    "UNSUPPORTED_MODEL", "Editing this model type is not implemented"
                )
            target = safe_path(path, model.file)
            if hashlib.sha256(target.read_bytes()).hexdigest() != body.etag:
                raise error(
                    "EDIT_CONFLICT",
                    "Model changed since it was opened; reload before saving",
                    409,
                )
            if body.data.get("schema_version") != model.data.get("schema_version"):
                raise error(
                    "MODEL_VERSION", "Saving cannot change the model contract version"
                )
            problems = (
                validate_model(model.model_type, body.data)
                if suite
                else validate_network(body.data)
            )
            if suite and not problems:
                for study in value.studies:
                    if study.model_id == model.model_id and handler(model, study):
                        try:
                            inputs = context(
                                path,
                                value,
                                model,
                                study,
                                max_file_bytes,
                                max_data_bytes,
                            )
                        except (OSError, ValueError) as exc:
                            raise error(
                                getattr(exc, "code", "INPUT_READ"), str(exc)
                            ) from exc
                        inputs["model"] = body.data
                        problems.extend(validate_context(model.model_type, inputs))
            for study in value.studies:
                if (
                    study.model_id == model.model_id
                    and study.study_type == "motorstart"
                    and not problems
                    and study.request["motor"]["bus_id"]
                    not in {b["bus_id"] for b in body.data["buses"]}
                ):
                    problems.append(
                        diagnostic(
                            "UNKNOWN_BUS",
                            "Motor study still references this bus",
                            "motor",
                            study.request["motor"]["motor_id"],
                            "bus_id",
                        )
                    )
            for asset in value.assets:
                for ref in asset["representations"]:
                    if ref["model_id"] == model.model_id and not problems:
                        exists = (
                            ref["element_id"]
                            in elements(model.model_type, body.data).get(
                                ref["element_type"], set()
                            )
                            if suite
                            else any(
                                item[POWER_IDS[ref["element_type"]]]
                                == ref["element_id"]
                                for item in body.data.get(ref["element_type"], [])
                            )
                        )
                        if not exists:
                            problems.append(
                                diagnostic(
                                    "UNKNOWN_ELEMENT",
                                    "Asset still references the removed element",
                                    "asset",
                                    asset["asset_id"],
                                    "representations",
                                )
                            )
            if problems:
                raise ApiError(422, [d.to_dict() for d in problems])
            content = (json.dumps(body.data, indent=2, allow_nan=False) + "\n").encode()
            if len(content) > max_file_bytes or (
                not suite and len(body.data["buses"]) > max_buses
            ):
                raise error("INPUT_LIMIT", "Edited model exceeds configured size", 413)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=target.parent, delete=False
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
            except OSError as exc:
                raise error("MODEL_WRITE", "Model could not be saved", 500) from exc
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)
            return {
                "model_id": model.model_id,
                "etag": hashlib.sha256(content).hexdigest(),
                "diagnostics": [],
            }

    @app.post("/api/studies/run")
    def run_study(body: RunRequest):
        path, value, notes = project(body.project_path)
        matches = [s for s in value.studies if s.study_id == body.study_id]
        if len(matches) != 1:
            raise error(
                "UNKNOWN_STUDY",
                "Select one study ID",
                404,
                "study",
                body.study_id,
                "study_id",
            )
        study = matches[0]
        model = selected_model(value, study.model_id)
        suite = handler(model, study)
        if body.event_preview is not None and study.study_type != "plc.scan":
            raise error("PLC_EVENTS", "Input previews require a PLC scan study")
        if suite:
            if body.solver is not None:
                raise error(
                    "UNSUPPORTED_SOLVER",
                    "Suite engines are selected by their registered handler",
                )
            try:
                inputs = context(
                    path, value, model, study, max_file_bytes, max_data_bytes
                )
                if body.event_preview is not None:
                    from .plc import preview_events

                    inputs["project_name"] = value.name
                    inputs = preview_events(inputs, body.event_preview, max_data_bytes)
                problems = validate_context(model.model_type, inputs)
                if problems:
                    raise ApiError(422, [d.to_dict() for d in problems])
                response = engine.run(
                    {
                        **inputs,
                        "study_type": study.study_type,
                        "model_type": model.model_type,
                        "model_id": model.model_id,
                        "project_name": inputs.get("project_name", value.name),
                        "report_format": body.report_format,
                    }
                )
            except WorkerError as exc:
                raise error(
                    exc.code,
                    exc.message,
                    exc.status,
                    "study",
                    study.study_id,
                    "execution",
                ) from exc
            except (OSError, ValueError) as exc:
                raise error(getattr(exc, "code", "INPUT_READ"), str(exc)) from exc
            if response.get("error"):
                raise ApiError(422, response["diagnostics"])
            if study.study_type == "plc.scan":
                response["preview"] = body.event_preview is not None
                response["input_events"] = [
                    {"time_ms": round(row["time"] * 1000),
                     "values": {k: cell["value"] for k, cell in row["values"].items()}}
                    for row in inputs["series"]["samples"]
                ]
            response["project_diagnostics"] = notes
            return response
        if (
            study.study_type not in ("loadflow", "shortcircuit", "motorstart")
            or model.model_type != "power.network"
        ):
            raise error(
                "UNSUPPORTED_STUDY",
                "This stored study has no implemented engine",
                422,
                "study",
                study.study_id,
                "study_type",
            )
        if body.solver not in (None, "pandapower"):
            raise error(
                "UNSUPPORTED_SOLVER",
                "API studies currently use pandapower",
                422,
                "study",
                study.study_id,
                "solver",
            )
        if study.request.get("max_iterations", 0) > max_iterations:
            raise error("INPUT_LIMIT", "Study exceeds configured iteration limit", 413)
        try:
            response = engine.run(
                {
                    "study_type": study.study_type,
                    "network": model.data,
                    "request": study.request,
                    "project_name": value.name,
                    "model_id": model.model_id,
                    "report_format": body.report_format,
                }
            )
        except WorkerError as exc:
            raise error(
                exc.code, exc.message, exc.status, "study", study.study_id, "execution"
            ) from exc
        if response.get("error"):
            raise ApiError(422, response["diagnostics"])
        response["project_diagnostics"] = notes
        return response

    register_v1(app, root, engine, max_file_bytes)
    return app
