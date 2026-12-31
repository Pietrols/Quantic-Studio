"""Solar plants of a project: files, equipment, the plan while it is drawn, studies and the link to the network.

solar/<id>.json   weather, demand profile or picture; written once, never changed
results/solar.<study>/   runs of one study, beside the runs of the network
"""
import base64
import binascii
import hashlib
import json
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from qe_core.power import validate_network_v1
from qe_core.results import ResultStore
from qe_core.solar import (
    resolve,
    resolve_design,
    validate_solar,
    validate_solar_file,
    zone_of,
)
from qe_core.studies import canonical_input_hash
from qe_pv.adapters.pvlib import library
from qe_pv.adapters.pvlib.weather import average_days, read_profile, read_weather
from qe_pv.plant.cad import DrawingError, read_dxf
from qe_pv.plant.measured import MeasuredError, compare
from qe_pv.plant.operation import through_inverters
from qe_pv.plant.replay import ReplayError, pack, report, unpack
from qe_pv.plant.series import MOST, refuse_values, run_series
from qe_pv.plant.simulate import grid_limit
from qe_pv.plant.study import ENGINE, preview, run
from qe_pv.plant.weather import WeatherError, arrays, check, thin
from qe_report import PDFRenderError, render_pdf
from qe_report.pv.drawings import layout_dxf, single_line_svg
from qe_report.pv.plant import render_solar

from qe_api.runner import WorkerError

from .execute import PROGRESS
from .jobs import Job
from .store import NAME, StoreError, fail

# Headings of the table of hours, in the order of the energy.
COLUMNS = {"ghi": "light_level_ground_w_m2", "plane": "light_modules_w_m2", "air_c": "air_deg_c", "cell_c": "cells_deg_c", "dc_kw": "modules_kw", "inverter_kw": "inverters_kw", "meter_kw": "meter_kw", "demand_kw": "demand_kw", "grid_on": "grid_on", "served_kw": "served_kw", "imported_kw": "from_grid_kw",
           "exported_kw": "into_grid_kw", "charged_kw": "into_battery_kw", "discharged_kw": "from_battery_kw", "charge_kwh": "battery_kwh", "generated_kw": "generator_kw", "fuel_l_per_h": "fuel_l_per_h", "not_made_kw": "sun_not_made_kw", "no_voltage_kw": "sun_lost_in_outage_kw", "dumped_kw": "generator_surplus_kw",
           "battery_loss_kw": "battery_loss_kw", "unmet_kw": "missing_kw", "critical_unmet_kw": "missing_critical_kw", "pump_kw": "pump_kw", "pump_direct_kw": "pump_straight_from_sun_kw", "water_m3_h": "water_m3_per_h", "tank_m3": "tank_m3"}
WEATHER = ("ghi", "plane", "air_c")  # what comes from the weather file; the light on the modules leads straight back to it
PVGIS = "https://re.jrc.ec.europa.eu/api/v5_3/tmy"
MOST_FILES, MOST_BYTES = 60, 24_000_000


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewFile(Strict):
    id: str
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["weather", "profile", "picture"]
    text: str
    time_zone: str | None = None
    mark: Literal["start", "middle", "end"] = "start"
    source: str | None = None
    rights: Literal["may_share", "own_use", "unknown"] = "unknown"


class Averages(Strict):
    id: str
    name: str = Field(min_length=1, max_length=200)
    site: dict[str, Any]
    ghi_kwh_m2: list[float] = Field(min_length=12, max_length=12)
    air_c: list[float] = Field(min_length=12, max_length=12)
    daily_range_k: float = Field(ge=0, le=40)


class Place(Strict):
    id: str
    name: str = Field(min_length=1, max_length=200)
    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)


class Equipment(Strict):
    kind: Literal["pan", "ond"]
    text: str


class Sketch(Strict):
    text: str = Field(max_length=MOST_BYTES)
    unit_m: float | None = Field(default=None, gt=0, le=10000)


class Draft(Strict):
    data: Any


class DesignDraft(Draft):
    design_id: str


class Study(Strict):
    study_id: str


class Series(Study):
    parameter: Literal["tilt_deg", "azimuth_deg", "pitch_m", "dc_ac_ratio"]
    values: list[float] = Field(min_length=2, max_length=MOST)


class Compare(Study):
    run_id: str
    profile_id: str


class Archive(Strict):
    data: str = Field(max_length=2 * MOST_BYTES)


class ToNetwork(Strict):
    study_id: str
    run_id: str
    terminal_id: str
    moment: Literal["highest_sun", "highest_import", "highest_export"] | int = "highest_sun"


def execute(payload):
    """Worker side."""
    def progress(part, text):
        print(PROGRESS + json.dumps({"done": round(part * 100), "total": 100, "text": text}), file=sys.stderr, flush=True)

    if payload.get("replay"):
        result, notes = run(payload["design"], payload["weather"], payload["profiles"], progress)
        if result is not None:
            result = report(payload["replay"]["result"], result, payload["replay"]["manifest"])
    elif payload.get("series"):
        result, notes = run_series(payload["design"], payload["weather"], payload["profiles"], payload["series"]["parameter"], payload["series"]["values"], progress)
    else:
        result, notes = run(payload["design"], payload["weather"], payload["profiles"], progress)
    return {"error": True, "diagnostics": notes} if result is None else {"result": result, "diagnostics": notes}


def digest(design, files):
    return canonical_input_hash({"design": design, "files": files, "engine": ENGINE})


class SolarJob(Job):
    study_type, engine, package = "solar.v1", ENGINE, "qe-pv"
    parts = 5  # times the limit of a normal study: a large field on a hill takes minutes. The user sees the progress and can stop it

    def __init__(self, project, folder, payload, revision, study_id, files):
        self.study_id, self.files = study_id, files
        super().__init__(project, folder, payload, revision)

    def names(self):
        return f"solar.{self.study_id}", self.study_id, digest(self.payload["design"], self.files)

    def judge(self, envelope, answer):
        result, notes = answer["result"], answer["diagnostics"]
        # The calculation of one interval, all hours and the drawing lie in the trace beside the tables.
        trace = {k: result.pop(k) for k in ("working", "series", "drawing")}
        envelope.update(lifecycle="completed", convergence="converged", diagnostics=notes, limit_assessment="violated" if any(n["severity"] == "error" for n in notes) else "passed", valid_result=True, trace_ref=f"{envelope['run_id']}.trace.json")
        return result, trace


class SeriesJob(SolarJob):
    def __init__(self, *args):
        super().__init__(*args)
        self.parts = SolarJob.parts * len(self.payload["series"]["values"])

    def names(self):
        design = {"design": self.payload["design"], "series": self.payload["series"]}
        return f"series.{self.study_id}", self.payload["series"]["parameter"], digest(design, self.files)

    def judge(self, envelope, answer):
        envelope.update(lifecycle="completed", convergence="converged", diagnostics=answer["diagnostics"], limit_assessment="not_evaluated", valid_result=True, trace_ref=f"{envelope['run_id']}.trace.json")
        # The calculation of one interval and the bill of each value lie in the trace.
        return answer["result"], {"working": answer["result"].pop("working")}


class ReplayJob(SolarJob):
    """An archive calculated again. Its answer belongs to no study of the project."""

    def names(self):
        return "replay.solar", self.study_id, digest(self.payload["design"], self.files)

    def judge(self, envelope, answer):
        same = answer["result"]["same"]
        envelope.update(lifecycle="completed", convergence="converged", diagnostics=answer["diagnostics"], limit_assessment="passed" if same else "violated", valid_result=True, trace_ref=f"{envelope['run_id']}.trace.json")
        return answer["result"], []


class Files:
    """The files of one project."""

    def __init__(self, project):
        self.folder = Path(project) / "solar"

    def path(self, name):
        if not NAME.fullmatch(name):
            raise fail(422, "FILE_NAME", "Use letters, digits, dot, dash and underscore", name, "id", "solar_file")
        path = self.folder / f"{name}.json"
        if self.folder.is_symlink() or path.is_symlink():
            raise fail(422, "PROJECT_PATH", "Project files must not be symlinks", name, "id", "solar_file")
        return path

    def raw(self, name):
        path = self.path(name)
        if not path.is_file() or path.stat().st_size > MOST_BYTES:
            raise fail(404, "UNKNOWN_FILE", "No such file in this project", name, "id", "solar_file")
        return path.read_bytes()

    def read(self, name):
        return json.loads(self.raw(name))

    def list(self):
        rows = []
        for path in sorted(self.folder.glob("*.json")) if self.folder.is_dir() and not self.folder.is_symlink() else []:
            if path.is_symlink() or not NAME.fullmatch(path.stem):
                continue
            try:
                d = json.loads(path.read_bytes())
                row = {"id": path.stem, "kind": d["kind"], "name": d["name"], "source": d["source"]}
                if d["kind"] == "weather":
                    hours = d["step_minutes"] / 60
                    row |= {"nature": d["nature"], "start_utc": d["start_utc"], "step_minutes": d["step_minutes"], "days": len(d["ghi"]) * hours / 24, "ghi_kwh_m2": sum(d["ghi"]) * hours / 1000, "mean_air_c": sum(d["air_c"]) / len(d["air_c"]), "latitude_deg": d["latitude_deg"], "longitude_deg": d["longitude_deg"], "notes": d["notes"], "rights": d.get("rights", "unknown")}
                elif d["kind"] == "profile":
                    row |= {"start_utc": d["start_utc"], "step_minutes": d["step_minutes"], "days": len(d["kw"]) * d["step_minutes"] / 1440, "energy_kwh": sum(d["kw"]) * d["step_minutes"] / 60, "highest_kw": max(d["kw"])}
                else:
                    row["aspect"] = d["aspect"]
                rows.append(row)
            except (OSError, ValueError, KeyError, TypeError):
                rows.append({"id": path.stem, "kind": "unreadable", "name": path.stem, "source": ""})
        return rows

    def names(self):
        rows = self.list()
        return {k: {r["id"] for r in rows if r["kind"] == k} for k in ("weather", "profile", "picture")}

    def add(self, store, value):
        problems = validate_solar_file(value)
        if problems:
            raise StoreError(422, problems)
        path = self.path(value["id"])
        if path.exists():
            raise fail(409, "FILE_EXISTS", "This project already has a file with this id", value["id"], "id", "solar_file")
        self.folder.mkdir(exist_ok=True)
        if len(list(self.folder.glob("*.json"))) >= MOST_FILES:
            raise fail(409, "TOO_MANY_FILES", f"A project holds at most {MOST_FILES} solar files", value["id"], "id", "solar_file")
        store._write(path, json.dumps(value, separators=(",", ":"), allow_nan=False).encode())

    def hashes(self, design_study, operation):
        names = [design_study["weather_id"]] + ([operation["demand"]["profile_id"]] if operation and operation["demand"]["kind"] == "file" else [])
        return {n: hashlib.sha256(self.raw(n)).hexdigest() for n in names}


def read_picture(body):
    found = re.fullmatch(r"([\d.]+)\|(data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+)", body.text.strip())
    if not found:
        raise library.FileProblem("Pictures must be PNG, JPEG or WebP")
    return {"schema_version": "1.0.0", "kind": "picture", "id": body.id, "name": body.name, "source": body.source or "Picture of the user", "data_url": found[2], "aspect": float(found[1])}


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as answer:  # noqa: S310  the address is a constant of this file
        return answer.read(MOST_BYTES).decode("utf-8")


def register(api, store, jobs, lock):
    def refuse(exc, identifier, kind="solar_file"):
        return fail(422, "FILE_REFUSED", str(exc), identifier, "text", kind)

    def document(project):
        with lock:
            return store.read(project)

    def study(value, identifier):
        row = next((s for s in value["studies"] if s["id"] == identifier), None)
        if row is None:
            raise fail(404, "UNKNOWN_STUDY", "No such solar study", identifier, "study_id", "study")
        return row

    def state(project, identifier):
        """(design, hashes of its files) as they are now, or None when they do not make sense any more."""
        value = document(project)["solar"]["data"]
        files = Files(store.folder(project))
        row = study(value, identifier)
        if validate_solar(value, files.names()):
            return None
        design = resolve(value, identifier)
        return design, files.hashes(row, design["operation"])

    def stored(project, identifier, run_id):
        value = document(project)["solar"]["data"]
        study(value, identifier)
        try:
            found = ResultStore(store.folder(project)).get(f"solar.{identifier}", run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored run with this id", run_id, "run_id", "run") from exc
        now = state(project, identifier)
        found["freshness"] = "current" if now and digest(*now) == found["envelope"]["input_hash"] else "stale"
        trace = found.pop("trace")
        if found["result"] is not None:
            found["result"] |= trace
        return value, found

    @api.get("/solar/equipment/{kind}")
    def search(kind: Literal["modules", "inverters"], words: str = "", limit: int = 50):
        return library.search(kind, words, max(1, min(limit, 200)))

    @api.get("/solar/equipment/{kind}/{name}")
    def equipment(kind: Literal["modules", "inverters"], name: str):
        try:
            value, notes = (library.library_module if kind == "modules" else library.library_inverter)(name)
        except KeyError as exc:
            raise fail(404, "UNKNOWN_EQUIPMENT", "The library has no entry with this name", name, "name", kind) from exc
        return {"value": value, "notes": notes}

    @api.post("/solar/equipment-file")
    def equipment_file(body: Equipment):
        try:
            value, notes = (library.read_pan if body.kind == "pan" else library.read_ond)(body.text)
        except (library.FileProblem, ZeroDivisionError, OverflowError) as exc:
            raise refuse(exc, body.kind, "equipment") from exc
        return {"value": value, "notes": notes}

    @api.post("/solar/sketch")
    def sketch(body: Sketch):
        """Outlines of a drawing in DXF, in metres. Nothing is stored; the user chooses what becomes an area or an obstacle."""
        try:
            return read_dxf(body.text, body.unit_m)
        except (DrawingError, ValueError, OverflowError, KeyError) as exc:
            raise fail(422, "DRAWING_REFUSED", str(exc) if isinstance(exc, DrawingError) else "The drawing is damaged: a coordinate is no number", "drawing", "text", "drawing") from exc

    @api.get("/projects/{project}/solar/files")
    def files(project: str):
        return {"files": Files(store.folder(project)).list()}

    @api.get("/projects/{project}/solar/files/{name}")
    def file(project: str, name: str):
        return Files(store.folder(project)).read(name)

    @api.post("/projects/{project}/solar/files", status_code=201)
    def add_file(project: str, body: NewFile):
        folder = Files(store.folder(project))
        try:
            options = {"time_zone": body.time_zone, "mark": body.mark, "source": body.source}
            if body.kind == "picture":
                value = read_picture(body)
            else:
                value = thin(read_weather(body.name, body.text, body.id, options)) | {"rights": body.rights} if body.kind == "weather" else read_profile(body.name, body.text, body.id, options)
        except (library.FileProblem, KeyError, ValueError, StopIteration) as exc:
            raise refuse(exc if str(exc) else "The file could not be read", body.id) from exc
        with lock:
            folder.add(store, value)
        return next(r for r in folder.list() if r["id"] == body.id)

    @api.post("/projects/{project}/solar/average-days", status_code=201)
    def averages(project: str, body: Averages):
        folder = Files(store.folder(project))
        try:
            value = average_days(body.name, body.id, body.site, body.ghi_kwh_m2, body.air_c, body.daily_range_k)
        except (ValueError, KeyError, TypeError) as exc:
            raise refuse(exc, body.id) from exc
        with lock:
            folder.add(store, value)
        return next(r for r in folder.list() if r["id"] == body.id)

    @api.post("/projects/{project}/solar/pvgis", status_code=201)
    def pvgis(project: str, body: Place):
        """The typical year of PVGIS for a place. This is the only request that leaves the computer, and only when the user asks for it."""
        folder = Files(store.folder(project))
        folder.path(body.id)
        url = f"{PVGIS}?{urllib.parse.urlencode({'lat': body.latitude_deg, 'lon': body.longitude_deg, 'outputformat': 'json'})}"
        try:
            text = fetch(url)
        except urllib.error.HTTPError as exc:
            raise fail(502, "PVGIS_REFUSED", f"PVGIS answered {exc.code}. It has no data for the sea and some far regions", body.id, "latitude_deg", "solar_file") from exc
        except (OSError, ValueError) as exc:
            raise fail(502, "PVGIS_UNREACHABLE", f"PVGIS could not be reached: {exc}. Download the file in a browser and import it", body.id, "text", "solar_file") from exc
        try:
            value = read_weather(body.name, text, body.id)
        except (library.FileProblem, KeyError, ValueError) as exc:
            raise refuse(exc, body.id) from exc
        with lock:
            folder.add(store, value)
        return next(r for r in folder.list() if r["id"] == body.id)

    @api.post("/projects/{project}/solar/files/{name}/remove")
    def remove(project: str, name: str):
        with lock:
            value, folder = document(project)["solar"]["data"], Files(store.folder(project))
            users = [s["name"] for s in value["studies"] if s["weather_id"] == name] + [o["name"] for o in value["operations"] if o["demand"].get("profile_id") == name] + (["the plan"] if value["site"]["underlay"] and value["site"]["underlay"]["picture_id"] == name else [])
            if users:
                raise fail(409, "FILE_IN_USE", f"Still used by {', '.join(users)}", name, "id", "solar_file")
            folder.raw(name)
            folder.path(name).unlink()
        return {"removed": name}

    @api.post("/projects/{project}/solar/files/{name}/check")
    def check_file(project: str, name: str, body: Draft):
        """The weather against the sun at the site of a draft, saved or not."""
        weather = Files(store.folder(project)).read(name)
        problems = validate_solar(body.data)
        if problems:
            raise StoreError(422, problems)
        site = body.data["site"]
        if weather["kind"] != "weather":
            raise fail(422, "NOT_WEATHER", "Only weather can be checked", name, "id", "solar_file")
        try:
            notes = check(arrays(weather, site), weather, site)
        except WeatherError as exc:
            notes = [("WEATHER_REFUSED", "error", str(exc))]
        return {"diagnostics": [{"code": c, "severity": s, "message": t, "element_ref": {"element_type": "solar_file", "element_id": name, "field": "ghi"}} for c, s, t in notes]}

    @api.post("/projects/{project}/solar/preview")
    def plan(project: str, body: DesignDraft):
        """Modules, strings and voltages of an unsaved design. Nothing is written."""
        store.folder(project)
        problems = validate_solar(body.data)
        if problems:
            return {"drawing": None, "diagnostics": [p.to_dict() for p in problems]}
        if body.design_id not in {d["id"] for d in body.data["designs"]}:
            raise fail(404, "UNKNOWN_DESIGN", "No such design", body.design_id, "design_id", "design")
        drawing, notes = preview(resolve_design(body.data, body.design_id))
        return {"drawing": drawing, "diagnostics": notes}

    def launch(project, study_id, kind, more):
        documents, files = document(project), Files(store.folder(project))
        value = documents["solar"]["data"]
        row = study(value, study_id)
        problems = validate_solar(value, files.names())
        if problems:
            raise StoreError(422, problems)
        design = resolve(value, study_id)
        hashes = files.hashes(row, design["operation"])
        profiles = {n: files.read(n) for n in hashes if n != row["weather_id"] or (design["operation"] and design["operation"]["demand"].get("profile_id") == n)}
        job = kind(project, store.folder(project), {"design": design, "weather": files.read(row["weather_id"]), "profiles": profiles, **more}, documents["solar"]["etag"], study_id, hashes)
        try:
            jobs.start(job)
        except WorkerError as exc:
            raise fail(exc.status, exc.code, exc.message, study_id, "execution", "study") from exc
        return {"run_id": job.id, "input_hash": job.envelope["input_hash"]}

    @api.post("/projects/{project}/solar/runs", status_code=202)
    def start(project: str, body: Study):
        return launch(project, body.study_id, SolarJob, {})

    @api.post("/projects/{project}/solar/series", status_code=202)
    def start_series(project: str, body: Series):
        """One study again and again with one value changed."""
        if text := refuse_values(body.parameter, body.values):
            raise fail(422, "VALUE_RANGE", text, body.study_id, f"values ({body.parameter})", "study")
        return launch(project, body.study_id, SeriesJob, {"series": {"parameter": body.parameter, "values": sorted(set(body.values))}})

    @api.get("/projects/{project}/solar/studies/{identifier}/series/{run_id}")
    def series(project: str, identifier: str, run_id: str):
        study(document(project)["solar"]["data"], identifier)
        try:
            found = ResultStore(store.folder(project)).get(f"series.{identifier}", run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored series with this id", run_id, "run_id", "run") from exc
        if found["result"] is not None:
            found["result"] |= found["trace"]
        return {"envelope": found["envelope"], "result": found["result"]}

    @api.get("/projects/{project}/solar/studies/{identifier}/runs")
    def runs(project: str, identifier: str):
        now = state(project, identifier)
        rows = ResultStore(store.folder(project)).list(f"solar.{identifier}", digest(*now) if now else None)
        return {"runs": sorted(rows, key=lambda r: r["envelope"]["run_id"], reverse=True)}

    @api.get("/projects/{project}/solar/studies/{identifier}/runs/{run_id}")
    def result(project: str, identifier: str, run_id: str):
        return stored(project, identifier, run_id)[1]

    @api.get("/projects/{project}/solar/studies/{identifier}/runs/{run_id}/export")
    def export(project: str, identifier: str, run_id: str, format: Literal["markdown", "pdf", "csv", "dxf", "svg", "archive"] = "pdf", allow_stale: bool = False):
        """Report, hours as a table, layout as DXF, the single-line diagram as SVG, or inputs and result together to calculate again elsewhere."""
        value, found = stored(project, identifier, run_id)
        if found["result"] is None:
            raise fail(409, "NO_RESULT", "This run has no result to export", run_id, "run_id", "run")
        if found["freshness"] == "stale" and not allow_stale:
            raise fail(409, "STALE_RESULT", "The inputs changed after this run; confirm to export the historical result", run_id, "allow_stale", "run")
        r, row = found["result"], study(value, identifier)
        ending = {"markdown": "md", "archive": "zip"}.get(format, format)
        head = {"Content-Disposition": f'attachment; filename="{project}-{identifier}-{run_id}.{ending}"'}
        if format == "archive":
            if found["freshness"] != "current":
                raise fail(409, "STALE_RESULT", "The inputs of this run are gone, so nobody could calculate it again. Run the study and take the new result", run_id, "format", "run")
            folder = Files(store.folder(project))
            needed = {n: folder.raw(n) for n in folder.hashes(row, resolve(value, identifier)["operation"])}
            try:
                return Response(pack(value, identifier, needed, r, found["envelope"]), media_type="application/zip", headers=head)
            except ReplayError as exc:
                raise fail(409, "WEATHER_RIGHTS", str(exc), identifier, "weather_id", "study") from exc
        if format == "csv":
            closed = WEATHER if r.get("weather_rights") == "own_use" else ()
            columns = {title: r["series"]["columns"][k] for k, title in COLUMNS.items() if k in r["series"]["columns"] and k not in closed}
            first, step = datetime.fromisoformat(r["series"]["start_utc"].replace("Z", "+00:00")), timedelta(minutes=r["series"]["step_minutes"])
            lines = [",".join(["start_utc", *columns])]
            lines += [",".join([(first + k * step).isoformat().replace("+00:00", "Z"), *("" if v is None else f"{v:g}" for v in values)]) for k, values in enumerate(zip(*columns.values(), strict=True))]
            return Response("\n".join(lines) + "\n", media_type="text/csv", headers=head)
        if format in ("dxf", "svg"):
            # The plan of an old run cannot be drawn with walls that were moved since.
            design = next((d for d in value["designs"] if d["id"] == row["design_id"]), None) if found["freshness"] == "current" else None
            text = layout_dxf(r, design) if format == "dxf" else single_line_svg(r, row["name"])
            return Response(text, media_type="image/svg+xml" if format == "svg" else "image/vnd.dxf", headers=head)
        text = render_solar(r, value, row, found["envelope"], found["freshness"])
        if format == "markdown":
            return Response(text, media_type="text/markdown", headers=head)
        try:
            return Response(render_pdf(text), media_type="application/pdf", headers=head)
        except PDFRenderError as exc:
            raise fail(500, "REPORT_EXPORT", str(exc), run_id, "format", "run") from exc

    @api.post("/projects/{project}/solar/replay", status_code=202)
    def replay(project: str, body: Archive):
        """Calculates the run of an archive again and compares every number. The project itself is not touched."""
        folder = store.folder(project)
        try:
            found = unpack(base64.b64decode(body.data, validate=True))
        except (ReplayError, binascii.Error) as exc:
            raise fail(422, "ARCHIVE_REFUSED", str(exc) if isinstance(exc, ReplayError) else "The archive did not arrive whole", "archive", "data", "archive") from exc
        weather = found["files"][found["weather_id"]]
        payload = {"design": found["design"], "weather": weather, "profiles": {n: f for n, f in found["files"].items() if f["kind"] == "profile"}, "replay": {"result": found["result"], "manifest": found["manifest"]}}
        if digest(found["design"], found["hashes"]) != found["manifest"].get("input_hash"):
            raise fail(422, "ARCHIVE_REFUSED", "The inputs of this archive are not those of the run that it names, or another method made it", "archive", "input_hash", "archive")
        job = ReplayJob(project, folder, payload, "archive", found["manifest"]["study_id"], found["hashes"])
        try:
            jobs.start(job)
        except WorkerError as exc:
            raise fail(exc.status, exc.code, exc.message, "archive", "execution", "archive") from exc
        return {"run_id": job.id}

    @api.get("/projects/{project}/solar/replay/{run_id}")
    def replayed(project: str, run_id: str):
        try:
            found = ResultStore(store.folder(project)).get("replay.solar", run_id, None)
        except (OSError, ValueError) as exc:
            raise fail(404, "UNKNOWN_RUN", "No stored check with this id", run_id, "run_id", "run") from exc
        return {"envelope": found["envelope"], "result": found["result"]}

    @api.post("/projects/{project}/solar/compare")
    def beside_the_meter(project: str, body: Compare):
        """The stored result beside a meter. Hour by hour only when weather and meter belong to the same dates."""
        value, found = stored(project, body.study_id, body.run_id)
        if found["result"] is None or found["freshness"] != "current":
            raise fail(409, "STALE_RESULT", "Run the study again before it is compared", body.run_id, "run_id", "run")
        folder = Files(store.folder(project))
        meter, weather = folder.read(body.profile_id), folder.read(study(value, body.study_id)["weather_id"])
        if meter["kind"] != "profile":
            raise fail(422, "NOT_A_METER", "Choose a file with the power of a meter", body.profile_id, "profile_id", "solar_file")
        try:
            return compare(found["result"]["series"], meter, zone_of(value["site"]["time_zone"]), weather["nature"] in ("measured", "satellite")) | {"weather_nature": weather["nature"]}
        except MeasuredError as exc:
            raise fail(422, "NOT_COMPARABLE", str(exc), body.profile_id, "profile_id", "solar_file") from exc

    @api.post("/projects/{project}/solar/to-network")
    def to_network(project: str, body: ToNetwork):
        """Preview: the plant at one moment as a generator of the network, and the demand of that moment. The client saves it after the user agrees."""
        value, found = stored(project, body.study_id, body.run_id)
        if found["result"] is None or found["freshness"] != "current":
            raise fail(409, "STALE_RESULT", "Run the study again before its power goes into the network", body.run_id, "run_id", "run")
        network = document(project)["network"]["data"]
        if body.terminal_id not in {t["id"] for t in network["terminals"]}:
            raise fail(422, "UNKNOWN_TERMINAL", "The network has no such terminal", body.terminal_id, "terminal_id", "terminal")
        columns = found["result"]["series"]["columns"]
        kw = columns["meter_kw"]
        field = {"highest_import": "imported_kw", "highest_export": "exported_kw"}.get(body.moment)
        if field and field not in columns:
            raise fail(422, "NO_OPERATION", "This study has no demand. Choose the highest sun or an hour", body.study_id, "moment", "study")
        supplied = [i for i in range(len(kw)) if columns.get("grid_on", [1] * len(kw))[i]]
        if not isinstance(body.moment, int) and not supplied:
            raise fail(422, "NO_GRID", "This plant never works with a grid, so there is no moment for a load flow", body.study_id, "moment", "study")
        k = body.moment if isinstance(body.moment, int) else max(supplied, key=lambda i: (columns[field] if field else kw)[i])
        if not 0 <= k < len(kw):
            raise fail(422, "NO_SUCH_HOUR", "The result has no such interval", str(k), "moment", "study")
        # With an operation: what sun, battery and generator together put in at the terminal, beside the demand that the network has as a load.
        # The demand that is met, not all that is served: the own use of the plant at night never leaves it.
        # A pump that takes its power from the network of the site is a load of that network as well.
        load = columns["demand_kw"][k] + (columns["pump_kw"][k] - columns["pump_direct_kw"][k] if "pump_kw" in columns else 0.0) if "demand_kw" in columns else None
        net = load - columns["unmet_kw"][k] + columns["exported_kw"][k] - columns["imported_kw"][k] if "served_kw" in columns else kw[k]
        plant = found["result"]["plant"]
        row, design = study(value, body.study_id), resolve(value, body.study_id)
        delivery = design["conditions"]["delivery"]
        factor = delivery.get("power_factor", 1)
        # The power factor belongs to what really leaves the inverters, in the direction that the conditions name.
        battery = (design["operation"] or {}).get("battery")
        reactive = through_inverters({name: values[k] for name, values in columns.items()}, battery and battery["coupling"], grid_limit(delivery)) * math.tan(math.acos(factor)) * (-1 if delivery.get("reactive") == "take" else 1)
        if any(i.get("output") == "dc" for i in design["inverters"]):
            raise fail(422, "DIRECT_CURRENT", "This plant feeds a direct-current network. The load flow of the workbench is for alternating current", body.study_id, "terminal_id", "study")
        identifier = f"solar-{body.study_id}"
        row = {"id": identifier, "name": row["name"], "bus": {"terminal": body.terminal_id}, "p_mw": round(net / 1000, 6), "q_mvar": round(reactive / 1000, 6), "control": "pq", "sn_mva": round(plant["ac_kw"] / 1000, 6),
               "description": f"Solar plant, run {body.run_id}, interval {k}"}
        network = network | {"static_generators": [g for g in network["static_generators"] if g["id"] != identifier] + [row]}
        problems = validate_network_v1(network)
        if problems:
            raise StoreError(422, problems)
        start = found["result"]["series"]["start_utc"]
        return {"network": network, "generator": row, "interval": k, "start_utc": start, "step_minutes": found["result"]["series"]["step_minutes"], "demand_kw": load, "sun_kw": kw[k], "grid_on": bool(columns.get("grid_on", [1] * len(kw))[k])}
