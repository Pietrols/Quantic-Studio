"""Loopback-only sidecar. No credentials, file paths or project writes."""

import csv
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .design import Study
from .engine import simulate, snapshot
from .layout import Fill, fill
from .reports import export
from .resources import Resource, parse

ROOT = Path(__file__).parent
app = FastAPI(docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
pool = ThreadPoolExecutor(max_workers=2)
lock = Lock()
jobs = {}


@app.middleware("http")
async def local(request, call_next):
    if request.headers.get("origin", str(request.base_url).rstrip("/")) != str(
        request.base_url
    ).rstrip("/"):
        return Response(status_code=403)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > 10000000:
            return Response(status_code=413)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return Response(status_code=415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/demo")
def demo():
    return FileResponse(ROOT / "demo.json")


@app.post("/preview")
def preview(resource: Resource):
    try:
        rows, meta = parse(resource)
        return dict(**meta, sample=rows[:3])
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc


def calculate(job, study):
    def progress(done, total):
        if job["status"] == "cancelled":
            raise ValueError("Cancelled")
        job["progress"] = [done, total]

    try:
        data = simulate(study, progress)
        with lock:
            if job["status"] == "running":
                job.update(status="complete", result=data)
    except Exception as exc:  # noqa: BLE001 - always settle a failed background job
        with lock:
            if job["status"] == "running":
                job.update(status="failed", error=str(exc))
    finally:
        with lock:
            job["worker_active"] = False


@app.post("/runs")
def start(study: Study):
    token = secrets.token_hex(16)
    with lock:
        if sum(j["worker_active"] for j in jobs.values()) >= 2:
            raise HTTPException(429, "Two studies already running")
        while len(jobs) >= 6:
            del jobs[next(k for k, j in jobs.items() if not j["worker_active"])]
        jobs[token] = job = {
            "status": "running",
            "progress": [0, 0],
            "worker_active": True,
        }
        pool.submit(calculate, job, study)
    return {"token": token}


def get(token):
    with lock:
        if token not in jobs:
            raise HTTPException(404, "Expired run. Run the design again")
        return jobs[token]


@app.delete("/runs/{token}")
def cancel(token: str):
    job = get(token)
    with lock:
        if job["status"] == "running":
            job["status"] = "cancelled"
        return job["status"]


@app.get("/runs/{token}")
def read(token: str, offset: int = Query(0, ge=0)):
    job = get(token)
    with lock:
        if job["status"] != "complete":
            return job.copy()
        run = job["result"]
    rows = run["intervals"]
    return {
        "status": "complete",
        "summary": {k: v for k, v in run.items() if k != "intervals"},
        "page": rows[offset : offset + 25],
        "offset": offset,
    }


def complete(token):
    job = get(token)
    if job["status"] != "complete":
        raise HTTPException(409, "Study is not complete")
    return job["result"]


@app.get("/runs/{token}/export/{kind}")
def download(token: str, kind: str):
    try:
        data = export(complete(token), kind)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="solar.{kind}"'},
    )


@app.get("/runs/{token}/snapshot")
def handoff(token: str, terminal: str, revision: str, index: int):
    try:
        return snapshot(complete(token), index, terminal, revision)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/studio.js")
def script():
    return FileResponse(ROOT / "studio.js", media_type="text/javascript")


@app.post("/validate")
def validate(study: Study):
    return preview(study.resource)


@app.get("/compare/{left}/{right}/{kind}")
def comparison(left: str, right: str, kind: str):
    from .reports import compare

    try:
        data = compare(complete(left), complete(right), kind)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="comparison.{kind}"'},
    )


@app.get("/options.js")
def options_script():
    return FileResponse(ROOT / "options.js", media_type="text/javascript")


@app.post("/layout/fill")
def fill_layout(study: Study, spec: Fill):
    try:
        result, quantities = fill(study, spec)
        return {"strings": result.design.strings, "quantities": quantities}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
