"""Isolated counterfactual bus. Never allocate a grid result's energy twice."""

from typing import Annotated, Literal

import numpy as np
from pydantic import Field, model_validator

from .resources import Record

Positive = Annotated[float, Field(gt=0)]
Nonnegative = Annotated[float, Field(ge=0)]


class Pump(Record):
    source: str
    head_m: Positive
    capacity_m3: Positive
    opening_m3: Nonnegative
    withdrawal_m3h: Nonnegative
    curve_kw_m3h: list[tuple[Nonnegative, Nonnegative]] = Field(
        min_length=2, max_length=200
    )

    @model_validator(mode="after")
    def check(self):
        if self.opening_m3 > self.capacity_m3:
            raise ValueError("Opening tank exceeds capacity")
        if self.curve_kw_m3h[0] != (0.0, 0.0) or any(
            a >= b or x >= y
            for (a, x), (b, y) in zip(
                self.curve_kw_m3h[:-1], self.curve_kw_m3h[1:], strict=True
            )
        ):
            raise ValueError(
                "Pump input and flow must increase from zero at the specified head"
            )
        return self


class Island(Record):
    bus: Literal["standalone_ac", "regulated_dc"]
    supply_efficiency: float = Field(gt=0, le=1)
    bus_voltage_v: Positive
    bus_current_limit_a: Positive
    pump: Pump | None = None


def standalone(config, rows, results):
    """Independent, ideal regulated bus with priority electrical load then variable-speed pumping."""
    pump = config.pump
    tank = pump.opening_m3 if pump else 0.0
    if pump:
        power, flow = zip(*pump.curve_kw_m3h, strict=True)
    totals = {}
    for r, out in zip(rows, results, strict=True):
        p = out["kw"]
        source = p["ac"] if config.bus == "standalone_ac" else p["dc"] - p["cable"]
        available = min(
            source * config.supply_efficiency,
            config.bus_voltage_v * config.bus_current_limit_a / 1000,
        )
        served = min(available, r.demand_kw)
        spare = available - served
        used = volume = missing = 0.0
        if pump:
            withdrawal = pump.withdrawal_m3h * r.hours
            volume = min(
                float(np.interp(spare, power, flow)) * r.hours,
                pump.capacity_m3 - tank + withdrawal,
            )
            used = float(np.interp(volume / r.hours, flow, power))
            tank += volume - withdrawal
            missing = max(0.0, -tank)
            tank = max(0.0, tank)
        record = {
            "served_kwh": served * r.hours,
            "unmet_kwh": (r.demand_kw - served) * r.hours,
            "critical_unmet_kwh": max(0.0, r.critical_kw - served) * r.hours,
            "pump_kwh": used * r.hours,
            "spilled_kwh": max(0.0, spare - used) * r.hours,
            "conversion_and_limit_kwh": (source - available) * r.hours,
            "pumped_m3": volume,
            "unmet_m3": missing,
        }
        for k, v in record.items():
            totals[k] = totals.get(k, 0.0) + v
        out["standalone"] = record | {"closing_m3": tank}
    return totals | {"closing_m3": tank, "bus": config.bus}


class Sizing(Record):
    monthly_demand_kwh: list[Nonnegative] = Field(min_length=12, max_length=12)
    monthly_specific_kwh_kwp: list[Positive] = Field(min_length=12, max_length=12)

    def estimate(self):
        return {
            "mode": "preliminary monthly energy only",
            "minimum_kwp_by_month": [
                a / b
                for a, b in zip(
                    self.monthly_demand_kwh, self.monthly_specific_kwh_kwp, strict=True
                )
            ],
        }
