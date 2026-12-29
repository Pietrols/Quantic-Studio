"""Preserve CC-5 inputs and reconstruct a baseline without inventing missing plant data."""

import argparse
import base64
import json
from pathlib import Path

from qe_core.pv_contracts import validate_pv_weather
from qe_pv.adapters.pvlib import run_yield_study

from .resources import digest

FILES = {"model": "solar.json", "request": "yield.json", "data": "weather.json"}


def replay(bundle):
    if bundle["format"] != "solar-4-legacy-1":
        raise ValueError("Unexpected legacy format")
    raw = {
        role: base64.b64decode(bundle["files"][role], validate=True) for role in FILES
    }
    records = [
        {"role": k, "path": name, "sha256": digest(raw[k])} for k, name in FILES.items()
    ]
    if records != bundle["manifest"]:
        raise ValueError("Input hash mismatch")
    site, request, weather = (json.loads(raw[role]) for role in FILES)
    errors = validate_pv_weather(
        weather, request=request, site=site, raw_bytes=raw["data"]
    )
    if errors:
        raise ValueError(str(errors[0]))
    result, errors = run_yield_study(site, request, weather, input_files=records)
    if errors or result is None:
        raise ValueError(str(errors))
    return result["period"]


def migrate(folder):
    raw = {k: (folder / name).read_bytes() for k, name in FILES.items()}
    bundle = {
        "format": "solar-4-legacy-1",
        "manifest": [
            {"role": k, "path": name, "sha256": digest(raw[k])}
            for k, name in FILES.items()
        ],
        "files": {k: base64.b64encode(v).decode() for k, v in raw.items()},
        "requires_review": [
            "String topology and geometry",
            "MPPT and module ratings",
            "Route and meter losses",
            "Load, critical demand and outage series",
            "Resource rights and local calendar",
            "Inverter conversion method",
        ],
    }
    bundle["baseline"] = replay(bundle)
    return bundle


if __name__ == "__main__":
    cli = argparse.ArgumentParser(
        description="Local CC-5 archive. Only use files licensed for local storage."
    )
    cli.add_argument("source", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.source.is_dir():
        if not args.out:
            cli.error("Choose a new --out path for the local archive")
        value = migrate(args.source)
        with args.out.open("x") as stream:
            json.dump(value, stream)
        print(value["baseline"])
    else:
        value = json.loads(args.source.read_bytes())
        period = replay(value)
        if period != value["baseline"]:
            raise ValueError("Archived result does not match replay")
        print(period)
