"""Offline fixed-tilt CC-5 yield adapter using BSD-licensed pvlib.

Sources: docs/sources/entries/pv-cc5-contracts.yaml and docs/specs/pv-site-and-yield.md.
The module rating reference irradiance (1000 W/m2) is defined by PVWatts v5.
No default weather, equipment values or online lookups are used.
"""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pint
import pvlib
from qe_core.pv_contracts import validate_pv_weather
from qe_core.validation import diagnostic

_UNITS = pint.UnitRegistry()
SOURCE = {"citation": "pvlib 0.16.1; Dobos PVWatts v5, NREL/TP-6A20-62641", "locator": "PVWatts DC and inverter model parameter documentation"}


def _cell(v):
    return {"value": float(v), "status": "valid", "diagnostics": []}


def _utc(text):
    return datetime.fromisoformat(text)


def _stamp(time):
    return time.isoformat().replace("+00:00", "Z")


def _losses(value, stage, losses, outputs):
    for loss in losses:
        if loss["stage"] == stage:
            removed = value * loss["fraction"]
            outputs["loss." + loss["loss_id"]] = removed
            value -= removed
    return value


def array_output(array, module, inverter, site, weather, zenith, azimuth):
    """Single-interval original model assembly; all watts and irradiance are explicit."""
    tilt, surface = array["tilt_deg"], array["azimuth_deg"]
    beam = float(pvlib.irradiance.beam_component(tilt, surface, zenith, azimuth, weather["dni"])) if zenith < 90 else 0.0
    sky = float(pvlib.irradiance.isotropic(tilt, weather["dhi"]))
    ground = float(pvlib.irradiance.get_ground_diffuse(tilt, weather["ghi"], albedo=site["albedo"]))
    poa = beam + sky + ground
    out = {}
    effective = _losses(poa, "irradiance", site["losses"], out)
    temperature = module["temperature"]
    cell_temp = float(pvlib.temperature.ross(poa, weather["temperature"], noct=temperature["noct_c"])) if temperature["model"] == "ross" else weather["temperature"]
    rating = module["reference_dc_power_w"] * array["module_count"]
    dc_gross = max(0.0, float(pvlib.pvsystem.pvwatts_dc(
        effective, cell_temp, rating, module["power_temperature_coefficient_per_k"],
        temp_ref=module["reference_cell_temperature_c"],
    )))
    dc_net = _losses(dc_gross, "dc", site["losses"], out)
    ac_gross = float(pvlib.inverter.pvwatts(dc_net, inverter["dc_input_limit_w"],
                     eta_inv_nom=inverter["nominal_efficiency"],
                     eta_inv_ref=inverter["reference_efficiency"])) if dc_net > 0 else 0.0
    ac_net = _losses(ac_gross, "ac", site["losses"], out)
    out.update(sun_zenith_deg=zenith, sun_azimuth_deg=azimuth, poa_beam_w_m2=beam,
               poa_sky_w_m2=sky, poa_ground_w_m2=ground, poa_global_w_m2=poa,
               poa_effective_w_m2=effective, cell_temperature_c=cell_temp, dc_gross_w=dc_gross,
               dc_net_w=dc_net, ac_gross_w=ac_gross, ac_net_w=ac_net,
               inverter_loss_w=dc_net-ac_gross)
    return out


def run_yield_study(site, request, weather, *, input_files, timestamp=None):
    problems = validate_pv_weather(weather, request=request, site=site)
    if problems:
        return None, [p.to_dict() for p in problems]
    run = request["execution"]
    origin = _utc(run["time_axis"]["origin"])
    start_s, stop_s, step_s = (Decimal(str(run[k])) for k in ("start_time_s", "stop_time_s", "step_size_s"))
    count = int((stop_s-start_s)/step_s)
    start = origin + timedelta(seconds=float(start_s))
    stop = origin + timedelta(seconds=float(stop_s))
    duration = timedelta(seconds=float(step_s))
    lookup = {_utc(r["time"]): r for r in weather["samples"]}
    channels = request["weather"]["channels"]
    units = {s["signal_id"]: s["unit"] for s in weather["signals"]}
    modules = {m["module_id"]: m for m in site["modules"]}
    inverters = {i["inverter_id"]: i for i in site["inverters"]}
    diagnostics, rows, trace = [], [], []

    def packet(op, before, after, current, target, reached, inputs=None, outputs=None, issues=None):
        return {"schema_version": "0.1.0", "session_id": run["request_id"], "operation": op,
                "state_before": before, "state_after": after, "current_time_s": float(current),
                "requested_time_s": float(target), "reached_time_s": float(reached),
                "status": "failed" if issues else "success", "inputs": inputs or {},
                "outputs": outputs or {}, "diagnostics": issues or []}

    trace.append(packet("initialise", "instantiated", "initialized", start_s, start_s, start_s))
    # Stop at the first unavailable interval; do not bridge gaps or fabricate zero weather.
    converted = []
    for k in range(count):
        time = start + k*duration
        row = lookup.get(time)
        if row is None or any(row["values"].get(sid, {}).get("status") != "valid" for sid in channels.values()):
            diagnostics.append(diagnostic("PV_WEATHER_GAP", "Missing or invalid weather interval at " + _stamp(time),
                                          "study", run["study_id"], "weather.samples").to_dict())
            break
        values = {}
        for quantity, sid in channels.items():
            canonical = "degC" if quantity == "temperature" else "W/m^2"
            values[quantity] = float(_UNITS.Quantity(row["values"][sid]["value"], units[sid]).to(canonical).magnitude)
        converted.append(values)

    if converted:
        spa = request["solar_position"]
        times = pd.DatetimeIndex([start + i*duration + duration/2 for i in range(len(converted))])
        sun = pvlib.solarposition.spa_python(times, site["latitude_deg"], site["longitude_deg"],
                  altitude=site["elevation_m"], pressure=spa["pressure_pa"], temperature=spa["air_temperature_c"],
                  delta_t=spa["delta_t_s"], atmos_refract=spa["atmospheric_refraction_deg"], how="numpy")
        # Light arrives from the apparent direction, so refraction (pressure, air temperature)
        # is included, as in the topocentric zenith of NREL/TP-560-34302 Table A5.1.
        zenith, azimuth = sun["apparent_zenith"].tolist(), sun["azimuth"].tolist()
        for k, values in enumerate(converted):
            current = start_s + k*step_s
            state = "initialized" if k == 0 else "running"
            inputs = {sid: _cell(values[quantity]) for quantity, sid in channels.items()}
            outputs = {}
            ac = 0.0
            for array in site["arrays"]:
                out = array_output(array, modules[array["module_id"]], inverters[array["inverter_id"]],
                                   site, values, zenith[k], azimuth[k])
                ac += out["ac_net_w"]
                outputs.update({array["array_id"]+"."+name: _cell(value) for name, value in out.items()})
            outputs["site.ac_power_w"] = _cell(ac)
            if not all(math.isfinite(c["value"]) for c in outputs.values()):
                diagnostics = [diagnostic("PV_NUMERIC_FAILURE", "Nonfinite output at " + _stamp(start+k*duration),
                                          "study", run["study_id"], "execution").to_dict()]
                break
            trace.append(packet("set_inputs", state, state, current, current, current, inputs=inputs))
            trace.append(packet("step_to", state, "running", current, current+step_s, current+step_s))
            rows.append({"time": _stamp(start+k*duration), "end_time": _stamp(start+(k+1)*duration),
                         "values": {**inputs, **outputs}})
    reached = start_s + len(rows)*step_s
    if len(rows) < count:
        state = "running" if rows else "initialized"
        trace.append(packet("step_to", state, "error", reached, reached+step_s, reached, issues=diagnostics))

    def energy(a, b):
        contributions, seconds = [], 0.0
        for row in rows:
            left, right = max(a, _utc(row["time"])), min(b, _utc(row["end_time"]))
            if right > left:
                dt = (right-left).total_seconds()
                seconds += dt
                contributions.append(row["values"]["site.ac_power_w"]["value"]*dt/3600)
        return {"start": _stamp(a), "end": _stamp(b), "complete": seconds == (b-a).total_seconds(),
                "ac_energy_wh": math.fsum(contributions)}

    monthly = []
    a = start
    while a < stop:
        b = min(datetime(a.year+(a.month==12), a.month%12+1, 1, tzinfo=UTC), stop)
        monthly.append(energy(a,b))
        a = b
    period = energy(start, stop)
    full_year = period["complete"] and start == datetime(start.year,1,1,tzinfo=UTC) and stop == datetime(start.year+1,1,1,tzinfo=UTC)
    working = []
    if rows:
        hours = len(rows)*float(step_s)/3600
        working.append({"equation": "E=sum(P_i * dt_i)", "source": {"citation": "Gilman, SAM Photovoltaic Model Technical Reference (2015)", "locator": "pp. 55-56, net delivered energy"},
                        "substitutions": {"mean_power": _quantity(period["ac_energy_wh"]/hours,"W"), "covered_duration": _quantity(hours,"h")},
                        "result": _quantity(period["ac_energy_wh"],"Wh")})
        for array in site["arrays"]:
            prefix = array["array_id"] + "."
            v = rows[0]["values"]
            working.append({"equation":"POA = beam + sky + ground", "source":{"citation":"pvlib 0.16.1 irradiance documentation","locator":"beam_component, isotropic, get_ground_diffuse"},
                            "substitutions": {p:_quantity(v[prefix+"poa_"+p+"_w_m2"]["value"],"W/m^2") for p in ("beam","sky","ground")},
                            "result":_quantity(v[prefix+"poa_global_w_m2"]["value"],"W/m^2")})
    hashes = "".join(sorted(f["sha256"] for f in input_files))
    execution = {"schema_version": "0.1.0", "result_id": run["request_id"]+"-result",
                 "request_id":run["request_id"],"study_id":run["study_id"],"model_id":run["model_id"],
                 "status":"complete" if len(rows)==count else ("partial" if rows else "failed"),
                 "requested_end_time_s":float(stop_s), "reached_time_s":float(reached),
                 "series":{"schema_version":"0.1.0","series_id":run["request_id"]+"-trace",
                           "time_axis":run["time_axis"],"sampling":"interval_mean","signals":run["signals"],
                           "samples":rows,"diagnostics":[]}, "steps":trace,"working":working,
                 "model_versions":{run["model_id"]:site["schema_version"]},"input_files":input_files,
                 "provenance":{"solver_name":"qe_pv/pvlib","solver_version":pvlib.__version__,
                               "input_hash_sha256":hashlib.sha256(hashes.encode()).hexdigest(),
                               "timestamp":timestamp or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
                 "diagnostics":diagnostics}
    return {"schema_version":"0.1.0","execution":execution,"weather":request["weather"],
            "coverage":{"start":_stamp(start),"end":_stamp(stop),"expected_intervals":count,
                        "valid_intervals":len(rows),"invalid_intervals":0,"missing_intervals":count-len(rows)},
            "period":period,"monthly":monthly,"annual":period if full_year else None}, diagnostics


def _quantity(value, unit):
    return {"value":float(value),"unit":unit}
