"""Fixed-tilt screening. PVWatts DC and Ross sources in docs/sources/entries/pv-cc5-contracts.yaml."""

import math
from collections import defaultdict
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pvlib

from .iv import interpolate
from .lifetime import evaluate
from .optics import optics
from .resources import digest, hour_boundary, parse
from .specialist import standalone
from .storage import Storage

METHOD = (
    "solar-4.0.5 / SPA / isotropic / Ross / PVWatts DC / constant inverter efficiency"
)


def dispatch(ac, demand, critical, grid, d):
    """All powers in kW. Curtailment measured after the delivery loss."""
    limit = d.export_limit * (d.pf if d.limit_unit == "kVA" else 1)
    online = ac if grid else 0.0
    # Balanced three-phase feeder, constant supplied line voltage and power factor.
    cable = 0.0
    if d.ac_route_m:
        amps = online * 1000 / (math.sqrt(3) * d.ac_line_voltage_v * d.pf)
        cable = 3 * amps**2 * d.ac_route_m * d.ac_ohm_per_m / 1000
        if cable > online:
            raise ValueError("Calculated AC feeder loss exceeds available power")
    loss = (online - cable) * d.transformer_loss
    available = online - cable - loss
    idle = d.transformer_idle_kw if grid else 0.0
    aux = d.auxiliary_kw if grid else 0.0
    served = demand if grid else 0.0
    balance = available - aux - idle - served
    exported = min(limit, max(0.0, balance))
    return {
        "transformer": loss,
        "ac_cable": cable,
        "transformer_idle": idle,
        "outage_loss": ac - online,
        "auxiliary": aux,
        "demand": demand,
        "served": served,
        "unmet": demand - served,
        "critical_unmet": 0.0 if grid else critical,
        "imports_avoided": served - max(0.0, -balance),
        "grid_import": max(0.0, -balance),
        "grid_export": exported,
        "curtailed": max(0.0, balance - exported),
        "self_use": min(served, max(0.0, available - aux - idle)),
    }


def monthly(rows, results, zone):
    energy = defaultdict(lambda: defaultdict(float))
    for interval, row in zip(rows, results, strict=True):
        t = interval.start
        while t < interval.end:
            local = t.astimezone(zone)
            next_month = datetime(
                local.year + (local.month == 12), local.month % 12 + 1, 1, tzinfo=zone
            )
            stop = min(interval.end, next_month.astimezone(UTC))
            h = (stop - t).total_seconds() / 3600
            target = energy[local.strftime("%Y-%m")]
            for key, value in row["kw"].items():
                target[key] += value * h
            t = stop
    return dict(energy)


def thermal_mean(target, durations, initial, tau):
    """Exact mean and end of a first-order lag for piecewise constant targets."""
    means, ends = [], []
    state = initial
    for equilibrium, seconds in zip(target, durations, strict=True):
        x = seconds / tau
        fraction = -math.expm1(-x)
        means.append(equilibrium + (state - equilibrium) * fraction / x)
        state += (equilibrium - state) * fraction
        ends.append(state)
    return np.array(means), np.array(ends)


def check_balance(p, storage, hours):
    """Reject invalid interval ledgers before aggregating or publishing a result."""

    def equal(left, right, name):
        if not math.isclose(left, right, rel_tol=1e-10, abs_tol=1e-8):
            raise ValueError(f"{name} energy balance did not reconcile")

    if not all(math.isfinite(v) for v in (*p.values(), *storage.values())):
        raise ValueError("Nonfinite interval ledger")
    equal(
        p["dc"],
        sum(p[k] for k in ("cable", "conversion", "clipping", "ac"))
        + p.get("charge_dc", 0),
        "DC",
    )
    equal(
        p["ac"] + p["grid_import"] + p.get("battery_to_meter", 0),
        sum(
            p[k]
            for k in (
                "served",
                "grid_export",
                "transformer",
                "outage_loss",
                "auxiliary",
                "curtailed",
            )
        )
        + p.get("charge_ac", 0)
        + p.get("ac_cable", 0)
        + p.get("transformer_idle", 0),
        "AC",
    )
    equal(p["demand"], p["served"] + p["unmet"], "Demand")
    if storage:
        equal(
            storage["closing_kwh"] - storage["opening_kwh"],
            hours
            * (p["charge_dc"] + p["charge_ac"] - p["discharge"] - p["battery_loss"]),
            "Battery",
        )
        equal(
            storage["closing_kwh"],
            storage["initial_remaining_kwh"] + storage["solar_remaining_kwh"],
            "Energy origin",
        )


def simulate(study, progress=lambda *_: None):
    rows, provenance = parse(study.resource)
    d = study.design
    if len(rows) * len(d.strings) > 500000:
        raise ValueError("Reduce interval or string count for this local study")
    # Time-of-use dispatch and maintenance require actual decision boundaries.
    zone = ZoneInfo(study.resource.timezone)
    if (
        (study.battery and study.battery.strategy == "schedule")
        or (study.life and study.life.maintenance_hours)
    ) and any(r.end > hour_boundary(r.start, zone) for r in rows):
        raise ValueError(
            "Scheduled dispatch or maintenance requires intervals split at local hour boundaries"
        )
    progress(0, len(rows))
    times = pd.DatetimeIndex([r.start + (r.end - r.start) / 2 for r in rows])
    temp = np.array([r.air_c for r in rows])
    sun = pvlib.solarposition.spa_python(
        times,
        study.latitude,
        study.longitude,
        altitude=study.altitude_m,
        pressure=study.pressure_pa,
        temperature=temp,
        delta_t=study.delta_t_s,
        atmos_refract=study.refraction_deg,
    )
    zenith, bearing = sun.apparent_zenith.to_numpy(), sun.azimuth.to_numpy()
    ghi, dni, dhi = (
        np.array([getattr(r, k) for r in rows]) for k in ("ghi", "dni", "dhi")
    )
    gross = np.zeros(len(rows))
    cable = np.zeros(len(rows))
    detail = {}
    for s in sorted(d.strings, key=lambda x: x.id):
        progress(0, len(rows))
        beam, sky, ground, rear, geometry = optics(
            s, study.optics, zenith, bearing, ghi, dni, dhi, study.albedo
        )
        poa = beam + sky + ground + rear
        optical = (beam * d.beam_modifier + sky + ground + rear) * d.spectral_modifier
        optical *= 1 - np.divide(
            geometry["mismatch_wm2"], poa, out=np.zeros_like(poa), where=poa > 0
        )
        effective = optical * (1 - d.soiling)
        cell = pvlib.temperature.ross(poa, temp, noct=d.noct_c)
        end_cell = cell
        if d.transient:
            cell, end_cell = thermal_mean(
                cell,
                [r.hours * 3600 for r in rows],
                d.initial_cell_c,
                d.time_constant_s,
            )
        dc = np.maximum(
            0.0,
            pvlib.pvsystem.pvwatts_dc(
                effective, cell, s.modules * d.module_w, d.gamma_per_c
            ),
        )
        operating_v = np.full_like(dc, d.operating_vmp_v)
        if study.iv:
            module_power, operating_v, module_current = interpolate(
                study.iv, effective, cell
            )
            dc = module_power * s.modules
            active = dc > 0
            series_v = operating_v * s.modules
            if np.any(
                active & ((series_v < d.mppt_min_v) | (series_v > d.mppt_max_v))
            ) or np.any(module_current > d.max_string_a):
                raise ValueError(
                    f"{s.id}: tabulated I-V MPP outside rated operating limits"
                )
        optimiser_loss = np.zeros_like(dc)
        if study.optics and study.optics.shade_model == "optimiser":
            optimiser_loss = dc * (1 - study.optics.optimiser_efficiency)
            dc = dc - optimiser_loss
        amps = np.divide(
            dc, s.modules * operating_v, out=np.zeros_like(dc), where=operating_v > 0
        )
        wire = amps**2 * 2 * (s.route_m + s.rise_m) * d.ohm_per_m
        if (
            np.any(amps > d.max_string_a)
            or np.any(wire > dc)
            or not np.isfinite(dc + wire).all()
        ):
            raise ValueError(f"{s.id}: invalid string current, loss or output")
        gross += dc / 1000
        cable += wire / 1000
        detail[s.id] = {
            **geometry,
            "rear_effective_wm2": rear,
            "optimiser_loss_w": optimiser_loss,
            "beam_wm2": beam,
            "sky_wm2": sky,
            "ground_wm2": ground,
            "effective_wm2": effective,
            "cell_c": cell,
            "end_cell_c": end_cell,
            "poa_wm2": poa,
            "optical_loss_wm2": poa - optical,
            "soiling_loss_wm2": optical - effective,
            "dc_w": dc,
            "wire_w": wire,
            "operating_vmp_v": operating_v,
            "string_current_a": amps,
        }
    battery = Storage(study.battery, study.resource.timezone) if study.battery else None
    output = []
    for i, row in enumerate(rows):
        if i % 256 == 0:
            progress(i, len(rows))
        net = float(gross[i] - cable[i])
        potential = net * d.efficiency
        ac = min(d.ac_kw, potential)
        powers = dict(
            dc=float(gross[i]),
            cable=float(cable[i]),
            conversion=net - potential,
            clipping=potential - ac,
            ac=ac,
            **dispatch(ac, row.demand_kw, row.critical_kw, row.grid, d),
        )
        state = {}
        if battery:
            adjustments, state = battery.step(net, row, d)
            powers.update(adjustments)
        check_balance(powers, state, row.hours)
        output.append(
            {
                "start": row.start.isoformat(),
                "end": row.end.isoformat(),
                "grid": row.grid,
                **({"quality": row.quality} if row.quality else {}),
                "kw": powers,
                "storage": state,
                "strings": {
                    sid: {k: float(v[i]) for k, v in data.items()}
                    for sid, data in detail.items()
                },
            }
        )
    zone = ZoneInfo(study.resource.timezone)
    months = monthly(rows, output, zone)
    totals = {
        key: math.fsum(m[key] for m in months.values()) for key in output[0]["kw"]
    }
    year = rows[0].start.astimezone(zone).year
    complete = rows[0].start == datetime(year, 1, 1, tzinfo=zone) and rows[
        -1
    ].end == datetime(year + 1, 1, 1, tzinfo=zone)
    inputs = study.model_dump()
    inputs["design"]["strings"].sort(key=lambda s: s["id"])
    inputs["resource"].pop("csv_text")
    basis = {
        k: v
        for k, v in inputs.items()
        if k
        not in (
            "design",
            "optics",
            "iv",
            "battery",
            "life",
            "tariff",
            "uncertainty",
            "island",
        )
    }
    basis.update(meter=d.meter, series=provenance["canonical_sha256"])
    version = METHOD + " / pvlib " + pvlib.__version__
    peaks = {}
    for key in ("grid_import", "grid_export"):
        peaks[key] = max(
            (i for i, r in enumerate(output) if r["kw"][key] > 0),
            key=lambda i, k=key: output[i]["kw"][k],
            default=None,
        )
    if study.iv:
        version += " / tabulated IV instead of PVWatts DC"
    if study.optics:
        version += " / " + study.optics.shade_model + " shade"
    if d.transient:
        version += " / first-order thermal lag"
    analyses = evaluate(
        study, rows, output, totals["ac"] if complete else None, progress, dispatch
    )
    if study.island:
        analyses["standalone"] = standalone(study.island, rows, output)
    progress(len(rows), len(rows))
    return {
        "run_id": digest([inputs, provenance, version]),
        "basis": digest(basis),
        "peaks": peaks,
        "inputs": inputs,
        "provenance": provenance,
        "method": version,
        "analyses": analyses,
        "monthly_kwh": months,
        "totals_kwh": totals,
        "annual_ac_kwh": totals["ac"] if complete else None,
        "specific_kwh_kwp": totals["ac"]
        / (sum(s.modules for s in d.strings) * d.module_w / 1000),
        "intervals": output,
    }


def snapshot(result, index, terminal, network_revision):
    if (
        not terminal.strip()
        or not network_revision.strip()
        or not 0 <= index < len(result["intervals"])
    ):
        raise ValueError("Select a valid interval, network revision and terminal")
    row = result["intervals"][index]
    if not row["grid"]:
        raise ValueError("Grid unavailable. No islanding model")
    p = row["kw"]
    return {
        "status": "preview_only",
        "run_id": result["run_id"],
        "terminal": terminal,
        "network_revision": network_revision,
        "meter": result["inputs"]["design"]["meter"],
        "start": row["start"],
        "end": row["end"],
        "basis": "mean net injection, positive export",
        "p_mw": (p["grid_export"] - p["grid_import"]) / 1000,
        "q_mvar": None,
        "warning": "Reactive control and network validation required. No power study executed.",
    }
