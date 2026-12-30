"""Reproducible fictional annual cases and local performance measurements."""

import argparse
import json
import math
import platform
import resource
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .design import Study
from .engine import simulate
from .reports import export


def annual(step_minutes):
    """Synthetic diffuse-only intervals with repeating daily load and one outage."""
    demo = Path(__file__).with_name("demo.json")
    data = json.loads(demo.read_text())
    start = datetime(2022, 12, 31, 22, tzinfo=UTC)
    step = timedelta(minutes=step_minutes)
    count = 365 * 24 * 60 // step_minutes
    # Declared synthetic, because a flat day holds more light at dawn than the sun can give.
    lines = [data["resource"]["csv_text"].splitlines()[0] + ",quality"]
    for i in range(count):
        t = start + i * step
        hour = (i * step_minutes // 60) % 24
        sun = 400 if 6 <= hour < 18 else 0
        grid = int(hour != 12)
        lines.append(
            f"{t.isoformat()},{(t + step).isoformat()},{sun},0,{sun},25,3,1,{grid},synthetic"
        )
    data["resource"]["csv_text"] = "\n".join(lines)
    data["resource"]["revision"] = f"synthetic-year-{step_minutes}min"
    data["battery"] = {
        "coupling": "AC",
        "strategy": "self_use",
        "capacity_kwh": 10,
        "initial_kwh": 0,
        "reserve_kwh": 0,
        "charge_kw": 2,
        "discharge_kw": 2,
        "charge_efficiency": 0.9,
        "discharge_efficiency": 0.9,
        "backup": True,
        "peak_kw": 0,
        "discharge_hours": [],
    }
    return Study.model_validate(data)


def benchmark(minutes):
    started = time.perf_counter()
    study = annual(minutes)
    run = simulate(study)
    computed = time.perf_counter()
    csv_bytes = len(export(run, "csv"))
    elapsed = time.perf_counter()
    assert math.isclose(run["totals_kwh"]["demand"], 3 * 8760)
    assert run["annual_ac_kwh"] is not None
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "intervals": run["provenance"]["intervals"],
        "run_id": run["run_id"],
        "series_sha256": run["provenance"]["canonical_sha256"],
        "annual_potential_ac_kwh": run["annual_ac_kwh"],
        "critical_unmet_kwh": run["totals_kwh"]["critical_unmet"],
        "compute_seconds": round(computed - started, 3),
        "csv_seconds": round(elapsed - computed, 3),
        "csv_bytes": csv_bytes,
        "process_peak_rss_kib_linux": resource.getrusage(
            resource.RUSAGE_SELF
        ).ru_maxrss,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, choices=(15, 60), default=60)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.minutes), indent=2))
