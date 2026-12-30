"""Fixed-tilt screening. PVWatts DC and Ross sources in docs/sources/entries/pv-cc5-contracts.yaml."""

import math
from collections import defaultdict
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pvlib

from .handoff import InjectionPreview
from .iv import interpolate
from .lifetime import evaluate
from .optics import optics, row_spacing
from .resources import digest, hour_boundary, parse
from .specialist import standalone
from .storage import Storage
from .weather import check as check_weather

METHOD = (
    "solar-4.1.0 / SPA / isotropic / Ross / PVWatts DC / constant inverter efficiency"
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


def limits(study, rows, hottest):
    """What this result leaves out or could not check, in plain words. It travels with every report."""
    d, c, b, notes = study.design, study.optics, study.battery, []
    if not c or not c.regular_level_rows:
        if any(s.tilt for s in d.strings):
            notes.append(
                "Shading of one row by the next is not included. Close rows and a low sun give less energy than shown. Enable shading with regular level rows to include it."
            )
    else:
        notes.append(
            "Row shading takes away light in proportion to the shaded area. Real strings can lose more, because the weakest cells limit the current."
        )
        spacing = row_spacing(d.strings, c)
        if spacing is not None and abs(spacing - c.pitch_m) > 0.01 * c.pitch_m:
            notes.append(
                f"The rows in the layout stand {spacing:.3g} m apart, but the row pitch for shading is {c.pitch_m:g} m. The energy follows the pitch, not the layout."
            )
    coldest = min(r.air_c for r in rows)
    if d.cold_design_c is None:
        notes.append(
            f"The cold voltages carry no temperature, so nobody has checked them against the site. The coldest air in the data is {coldest:.1f} degC. Enter the cold design temperature."
        )
    if d.hot_design_c is None:
        notes.append(
            f"The hot voltage carries no temperature. The hottest cell in this run reaches {hottest:.1f} degC. Enter the hot design temperature."
        )
    elif hottest > d.hot_design_c:
        notes.append(
            f"Cells reach {hottest:.1f} degC, hotter than the {d.hot_design_c:g} degC of the hot voltage. The string can fall below the tracking range of the inverter."
        )
    if d.iam == "physical":
        notes.append(
            "The incidence-angle loss covers direct light. Diffuse light from sky and ground has none."
        )
    if b and b.backup:
        notes.append(
            "In an outage the balance of power and energy is checked, not voltage, frequency, inrush or protection of the island. Loads are assumed to shed so that they fit the supply."
        )
        if b.island_kw is None:
            notes.append(
                "No power limit is given for the inverter that forms the island. Enter the largest island load."
            )
    return notes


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
    notices = check_weather(rows, study)
    coldest = min(rows, key=lambda r: r.air_c)
    if d.cold_design_c is not None and coldest.air_c < d.cold_design_c:
        raise ValueError(
            f"The air falls to {coldest.air_c:.1f} degC at {coldest.start.isoformat()}, below the {d.cold_design_c:g} degC of the cold voltages. "
            "A cold module gives more voltage than was checked. Repeat the string design for the lower temperature"
        )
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
    hottest = -math.inf
    dim = [0, 0.0]  # intervals and kWh of light below the lowest I-V curve
    hours = np.array([r.hours for r in rows])
    for s in sorted(d.strings, key=lambda x: x.id):
        progress(0, len(rows))
        beam, sky, ground, rear, geometry = optics(
            s, study.optics, zenith, bearing, ghi, dni, dhi, study.albedo
        )
        poa = beam + sky + ground + rear
        modifier = d.beam_modifier
        if d.iam == "physical":
            modifier = np.nan_to_num(pvlib.iam.physical(geometry["incidence_deg"]))
        optical = (beam * modifier + sky + ground + rear) * d.spectral_modifier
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
        hottest = max(hottest, float(np.max(cell)), float(np.max(end_cell)))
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
            low = (effective > 0) & (effective < min(r[0] for r in study.iv.curves))
            dim[0] = max(dim[0], int(low.sum()))
            dim[1] += float(np.sum((dc * hours)[low])) / 1000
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
    notices += limits(study, rows, hottest)
    if dim[0]:
        rule = {
            "zero": "counted as no energy, so the result is a little too low",
            "scale_current": f"calculated from the lowest curve with less current ({dim[1]:.3g} kWh DC), so the result is a little too high",
        }[study.iv.below_lowest]
        notices.append(
            f"In up to {dim[0]} of {len(rows)} intervals the light is below the lowest I-V curve. It is {rule}."
        )
    if battery:
        dark = math.fsum(r.hours for r in rows if not r.grid) - math.fsum(
            r["storage"]["island_h"] for r in output
        )
        if study.battery.backup and dark > 0:
            notices.append(
                f"The battery was empty in {dark:g} h of outage. Without a battery that forms the voltage the solar inverter stops too, so nothing was supplied."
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
    if d.iam == "physical":
        version += " / physical incidence-angle modifier"
    if study.iv and study.iv.below_lowest != "refuse":
        version += " / low light " + study.iv.below_lowest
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
        "notices": notices,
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
    return InjectionPreview(
        run_id=result["run_id"],
        terminal=terminal,
        network_revision=network_revision,
        meter=result["inputs"]["design"]["meter"],
        interval_index=index,
        start=row["start"],
        end=row["end"],
        p_mw=(p["grid_export"] - p["grid_import"]) / 1000,
    ).payload()
