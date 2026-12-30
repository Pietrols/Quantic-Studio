"""Portable solar input and replay archives with strict manifest and permission checks."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .design import Study
from .engine import simulate
from .resources import digest, parse

MAX_PROJECT_BYTES = 10_000_000
MAX_RESULT_BYTES = 128 * 1024 * 1024


def portable(study):
    if not (
        study.resource.read and study.resource.cache and study.resource.redistribute
    ):
        raise ValueError("Resource rights block portable archive")
    _, provenance = parse(study.resource)
    content = study.model_dump_json(indent=2).encode()
    if len(content) > MAX_PROJECT_BYTES:
        raise ValueError("Project exceeds portable archive limit")
    manifest = {
        "format": "quantic-solar-input-v1",
        "project_sha256": digest(content),
        "variant": study.design.variant,
        "series_sha256": provenance["canonical_sha256"],
        "dropped_fields": [],
        "results": "omitted; rerun the archived inputs",
        "units": "SI engineering inputs; explicit field units",
    }
    return content, manifest


def pack(study, destination):
    content, manifest = portable(study)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr("study.json", content)
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
    return manifest


def unpack(source):
    with ZipFile(source) as archive:
        if sorted(archive.namelist()) != ["manifest.json", "study.json"]:
            raise ValueError("Unexpected or duplicate archive entries")
        if (
            archive.getinfo("study.json").file_size > MAX_PROJECT_BYTES
            or archive.getinfo("manifest.json").file_size > 8192
        ):
            raise ValueError("Archive size limit exceeded")
        raw = archive.read("study.json")
        manifest = json.loads(archive.read("manifest.json"))
    study = Study.model_validate_json(raw)
    canonical, expected = portable(study)
    if canonical != raw or manifest != expected:
        raise ValueError("Archive manifest or canonical project mismatch")
    return study


def run_content(study):
    """Archive a completed local run as reproducible project and result bytes."""
    project, manifest = portable(study)
    run = simulate(study)
    result = json.dumps(
        run, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if len(result) > MAX_RESULT_BYTES:
        raise ValueError("Result exceeds replay archive limit")
    manifest.update(
        format="quantic-solar-replay-v1",
        results="included; verified by full replay with the recorded model",
        result_sha256=digest(result),
        run_id=run["run_id"],
        method=run["method"],
    )
    return project, result, manifest


def pack_run(study, destination):
    project, result, manifest = run_content(study)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr("study.json", project)
        archive.writestr("result.json", result)
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
    return manifest


def verify_run(source):
    """Reject unverified results, even if archive hashes were recomputed by a sender."""
    limits = {
        "study.json": MAX_PROJECT_BYTES,
        "result.json": MAX_RESULT_BYTES,
        "manifest.json": 8192,
    }
    with ZipFile(source) as archive:
        if sorted(archive.namelist()) != sorted(limits):
            raise ValueError("Unexpected or duplicate replay archive entries")
        if any(
            archive.getinfo(name).file_size > limit for name, limit in limits.items()
        ):
            raise ValueError("Replay archive size limit exceeded")
        project = archive.read("study.json")
        result = archive.read("result.json")
        manifest = json.loads(archive.read("manifest.json"))
    study = Study.model_validate_json(project)
    canonical, expected_input = portable(study)
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != "quantic-solar-replay-v1"
        or canonical != project
        or manifest.get("project_sha256") != expected_input["project_sha256"]
        or manifest.get("result_sha256") != digest(result)
    ):
        raise ValueError("Replay archive integrity mismatch")
    _, replay, expected = run_content(study)
    if manifest != expected or result != replay:
        raise ValueError("Archived result does not match local model replay")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pack", "unpack", "pack-run", "verify-run"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.mode == "pack-run":
        print(
            json.dumps(
                pack_run(
                    Study.model_validate_json(args.source.read_bytes()),
                    args.destination,
                )
            )
        )
    elif args.mode == "verify-run":
        result = verify_run(args.source)
        with args.destination.open("xb") as target:
            target.write(result)
    elif args.mode == "pack":
        print(
            json.dumps(
                pack(
                    Study.model_validate_json(args.source.read_bytes()),
                    args.destination,
                )
            )
        )
    else:
        result = unpack(args.source)
        with args.destination.open("x") as target:
            target.write(result.model_dump_json(indent=2))
