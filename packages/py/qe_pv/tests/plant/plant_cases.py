"""Plants and weather for the tests. All equipment is made up; no maker's data."""
import copy
import math
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

MODULE = {"id": "M", "name": "Made-up 545 W", "technology": "mono", "length_m": 2.278, "width_m": 1.134, "p_mpp_w": 545.49, "i_sc_a": 13.85, "v_oc_v": 49.9, "i_mpp_a": 13.05, "v_mpp_v": 41.8,
          "alpha_isc_percent_per_k": 0.045, "beta_voc_percent_per_k": -0.26, "gamma_pmpp_percent_per_k": -0.34, "v_system_max_v": 1500, "bifaciality_percent": 0,
          "cells": {"in_series": 72, "across": 6, "along": 24, "diodes": 3, "half_cut": True}}
INVERTER = {"id": "I", "name": "Made-up 100 kW", "p_ac_kw": 100, "v_ac_v": 400, "p_dc_start_kw": 0.3, "v_mpp_min_v": 500, "v_mpp_max_v": 1000, "v_dc_max_v": 1100, "mppt_count": 5, "i_dc_max_a": 60, "night_w": 5,
            "efficiency": [{"v_dc_v": None, "points": [[5, 95], [10, 97], [20, 98], [30, 98.4], [50, 98.6], [75, 98.5], [100, 98.3]]}]}
CABLE = {"material": "copper", "mm2": 6}
CONDITIONS = {"sky_model": "perez", "glass": {"model": "fresnel"}, "soiling_percent": [3] * 12, "heat": {"absorption": 0.9, "u_constant": 29, "u_wind": 0}, "module_quality_loss_percent": 0, "first_light_loss_percent": 2,
              "yearly_loss_percent": 0.5, "year": 1, "spread": {"light_spread_percent": 3, "temperature_spread_k": 4, "tolerance_percent": [0, 2], "seed": 1}, "rear": None,
              "delivery": {"transformer": {"rated_kva": 250, "iron_kw": 0.4, "copper_kw": 2.5, "off_at_night": False}, "own_use_kw": 0.05, "own_use_night_kw": 0.02, "unavailable_percent": 1, "grid_limit_kw": None}}
SEGMENT = {"id": "A", "polygon": [[0, 0], [60, 0], [60, 40], [0, 40]], "module_id": "M", "racking": "fixed", "tilt_deg": 15, "azimuth_deg": 0, "orientation": "portrait", "frame": {"up": 2, "wide": 1}, "module_gap_m": 0.02, "frame_gap_m": 0.02,
           "row_spacing": {"mode": "pitch", "pitch_m": 7}, "setback_m": 1, "alignment": "left", "base_height_m": 0.6}
TRACKER = {"racking": "tracker", "azimuth_deg": 90, "base_height_m": 2, "frame": {"up": 1, "wide": 1}, "row_spacing": {"mode": "pitch", "pitch_m": 6}, "tracker": {"largest_angle_deg": 55, "backtrack": True}}
EAST_WEST = {"racking": "east_west", "tilt_deg": 10, "azimuth_deg": 90, "row_spacing": {"mode": "pitch", "pitch_m": 9.6, "ridge_gap_m": 0.05}}


def plant(*segments, keepouts=(), conditions=None, zone=None, module=None, inverter=None, site=None):
    segments = [SEGMENT | s for s in segments or ({},)]
    return copy.deepcopy({"modules": [MODULE | (module or {})], "inverters": [INVERTER | (inverter or {})], "segments": segments, "keepouts": list(keepouts),
                          "site": {"latitude_deg": -12.8, "longitude_deg": 28.2, "altitude_m": 1250, "albedo": [0.2] * 12, "horizon": [], "design_temperatures": {"cold_cell_c": 5, "hot_cell_c": 70}} | (site or {}),
                          "zones": [{"id": "Z", "segment_ids": [s["id"] for s in segments], "inverter_id": "I", "dc_ac_ratio": 1.2, "strategy": "along", "string_cable": CABLE, "main_cable": CABLE | {"mm2": 35}, "ac_cable": CABLE | {"mm2": 95}} | (zone or {})],
                          "conditions": CONDITIONS | (conditions or {})})


def wall(x, y, w, d, height, **more):
    return {"id": f"W{x}-{y}", "polygon": [[x, y], [x + w, y], [x + w, y + d], [x, y + d]], "height_m": height, "setback_m": 0.5} | more


def weather(days=(15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349), cloud=None):
    """Clear days by the formula of Haurwitz, written out here, for Kitwe time. With `cloud`, a part of the light becomes sky light."""
    rng = np.random.default_rng(3)
    out = {k: [] for k in ("start", "ghi", "dhi", "air_c")}
    phi = math.radians(-12.8)
    for n in days:
        tilt = math.radians(-23.44) * math.cos(2 * math.pi * (n + 10) / 365)
        for h in range(24):
            out["start"].append(datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=n - 1, hours=h - 2))
            w = math.radians(15 * (h + 0.5 - 12 + (28.2 - 30) / 15))
            up = max(0.0, math.sin(phi) * math.sin(tilt) + math.cos(phi) * math.cos(tilt) * math.cos(w))
            ghi = 1098 * up * math.exp(-0.057 / up) if up > 0 else 0.0
            grey = rng.uniform(0, 1) * (cloud or 0)
            out["ghi"].append(ghi * (1 - 0.6 * grey))
            out["dhi"].append(ghi * (0.12 + 0.28 * grey))
            out["air_c"].append(22 + 7 * math.sin((h - 9) / 24 * 2 * math.pi))
    n = len(out["ghi"])
    return {"start": out["start"], "hours": np.ones(n), **{k: np.array(out[k]) for k in ("ghi", "dhi", "air_c")}, "wind_ms": np.full(n, 2.0), "zone": ZoneInfo("Africa/Lusaka")}
