"""A run to take away: its inputs and its result in one archive, and the question whether this program finds the same again.

    solar.json        the project cut down to one study
    solar/<id>.json   its weather, and the demand file if it has one, byte for byte
    result.json       the stored result with its hours, drawing and calculation
    manifest.json     what produced it, and the SHA-256 of every other file

The hashes only find damage. Whoever changes a result can write new hashes as well. So the check runs the study again from the inputs of
the archive and compares every number. Only that shows that the result belongs to the inputs.
"""
import hashlib
import io
import json
import math
import re
import zlib
from lzma import LZMAError
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from qe_core.solar import pick, resolve, validate_solar, validate_solar_file

FORMAT = "quantic-solar-replay-1"
LIMITS = {"solar.json": 24_000_000, "result.json": 200_000_000, "manifest.json": 100_000}
FILE, FILE_BYTES, MOST_FILES = re.compile(r"solar/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})\.json"), 24_000_000, 2
SAME = 1e-9  # part by which two numbers may differ: the last digits of a processor and its library
SHOWN = 40


class ReplayError(ValueError):
    pass


def one_study(project, study_id):
    """The project with nothing but this study and what it uses. The background picture stays at home."""
    s = pick(project["studies"], study_id)
    design = pick(project["designs"], s["design_id"])
    return project | {"site": project["site"] | {"underlay": None}, "designs": [design], "studies": [s], "conditions": [pick(project["conditions"], s["conditions_id"])],
                      "operations": [pick(project["operations"], s["operation_id"])] if s["operation_id"] else [],
                      "modules": [m for m in project["modules"] if m["id"] in {x["module_id"] for x in design["segments"]}], "inverters": [i for i in project["inverters"] if i["id"] in {z["inverter_id"] for z in design["zones"]}]}


def pack(project, study_id, files, result, envelope):
    """Bytes of the archive. `files`: {id: bytes} of the weather and the demand file."""
    for name, raw in files.items():
        if json.loads(raw).get("rights") == "own_use":
            raise ReplayError(f"The weather {name} is for your own use only, so it must not go into an archive")
    parts = {"solar.json": json.dumps(one_study(project, study_id), indent=2).encode(), **{f"solar/{n}.json": raw for n, raw in files.items()}, "result.json": json.dumps(result, separators=(",", ":"), allow_nan=False).encode()}
    manifest = {"format": FORMAT, "study_id": study_id, "run_id": envelope["run_id"], "input_hash": envelope["input_hash"], "engine": envelope["engine"], "engine_version": envelope["engine_version"],
                "weather_rights": result.get("weather_rights", "unknown"), "sha256": {n: hashlib.sha256(raw).hexdigest() for n, raw in parts.items()}}
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for name, raw in {**parts, "manifest.json": json.dumps(manifest, indent=2).encode()}.items():
            archive.writestr(name, raw)
    return out.getvalue()


def unpack(data):
    """{"manifest", "design", "files", "result", "hashes"} of an archive that is whole and makes sense. Raises ReplayError."""
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            extra = [n for n in names if n not in LIMITS]
            if len(set(names)) < len(names) or not set(LIMITS) <= set(names) or len(extra) > MOST_FILES or not all(FILE.fullmatch(n) for n in extra):
                raise ReplayError("This is no archive of a solar run: files are missing, double or unknown")
            raw = {}
            for name in names:
                most = LIMITS.get(name, FILE_BYTES)
                with archive.open(name) as source:  # the size in the directory of a ZIP can lie, so the bytes are counted
                    raw[name] = source.read(most + 1)
                if len(raw[name]) > most:
                    raise ReplayError(f"{name} is larger than {most // 1_000_000} MB")
        manifest, result, project = (json.loads(raw[n]) for n in ("manifest.json", "result.json", "solar.json"))
        files = {FILE.fullmatch(n)[1]: json.loads(raw[n]) for n in extra}
    except (BadZipFile, zlib.error, LZMAError, UnicodeDecodeError, json.JSONDecodeError, NotImplementedError, RuntimeError, EOFError, OSError, RecursionError) as exc:
        raise ReplayError("The archive is damaged or is no ZIP file") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ReplayError(f"Unknown kind of archive. This program reads {FORMAT}")
    if manifest.get("sha256") != {n: hashlib.sha256(b).hexdigest() for n, b in raw.items() if n != "manifest.json"}:
        raise ReplayError("The archive was damaged or changed: its files do not match their SHA-256")
    for name, value in files.items():
        problems = validate_solar_file(value)
        if problems or value["id"] != name:
            raise ReplayError(f"File {name}: {problems[0].message if problems else 'its id is another one'}")
    problems = validate_solar(project, {k: {n for n, f in files.items() if f["kind"] == k} for k in ("weather", "profile", "picture")})
    if problems:
        raise ReplayError(f"The project in the archive makes no sense: {problems[0].message}")
    if not isinstance(result, dict) or [s["id"] for s in project["studies"]] != [manifest.get("study_id")]:
        raise ReplayError("The archive does not hold the one study that it names")
    return {"manifest": manifest, "design": resolve(project, manifest["study_id"]), "weather_id": project["studies"][0]["weather_id"], "files": files, "result": result, "hashes": {FILE.fullmatch(n)[1]: hashlib.sha256(raw[n]).hexdigest() for n in extra}}


def _number(x):
    """A finite number. An archive from elsewhere can hold anything that JSON lets through."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e300


def differences(old, new, path=""):
    """[(path, archived, now)] of everything that is not the same. Numbers may differ in their last digits."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [d for k in sorted({*old, *new}) for d in ([(f"{path}{k}", old.get(k, "missing"), new.get(k, "missing"))] if (k in old) != (k in new) else differences(old[k], new[k], f"{path}{k}."))]
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            return [(f"{path}length", len(old), len(new))]
        # Not `old == new`: for Python [False, True] equals [0.0, 1.0]. Two equal floats are the usual case and need no closer look.
        return [d for k, (a, b) in enumerate(zip(old, new, strict=True)) if not (type(a) is type(b) is float and a == b) for d in differences(a, b, f"{path}{k}.")]
    if _number(old) and _number(new):
        return [] if math.isclose(old, new, rel_tol=SAME, abs_tol=SAME) else [(path[:-1], old, new)]
    return [] if type(old) is type(new) and old == new else [(path[:-1], old, new)]


def report(archived, now, manifest):
    """The answer: same or not, and where. The version of the program is named apart, because a newer one may rightly find another number."""
    ours, theirs = ({k: v for k, v in r.items() if k != "engine_version"} for r in (now, archived))
    found = differences(theirs, ours)
    short = lambda x: x if _number(x) or isinstance(x, bool) or x is None else x[:200] if isinstance(x, str) else str(x)[:40] if isinstance(x, (int, float)) else type(x).__name__  # noqa: E731
    energy = archived.get("totals", {}).get("energy_kwh") if isinstance(archived.get("totals"), dict) else None
    return {"schema_version": "1.0.0", "status": "completed", "same": not found, "run_id": str(manifest.get("run_id")), "study_id": str(manifest.get("study_id")), "archived_version": str(archived.get("engine_version")), "version": now["engine_version"],
            "archived_energy_kwh": energy if _number(energy) else None, "energy_kwh": now["totals"]["energy_kwh"], "count": len(found), "differences": [{"path": p, "archived": short(a), "now": short(b)} for p, a, b in found[:SHOWN]]}
