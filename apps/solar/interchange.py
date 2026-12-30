"""Portable input-only solar archive with strict manifest and permission checks."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .design import Study
from .resources import digest, parse

MAX_PROJECT_BYTES = 10_000_000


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pack", "unpack"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.mode == "pack":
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
