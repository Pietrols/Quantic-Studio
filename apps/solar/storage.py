"""Chronological PV-only charging. Battery discharge cannot feed export."""

from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from .resources import Record

Efficiency = Annotated[float, Field(gt=0, le=1)]
Positive = Annotated[float, Field(gt=0)]


class Battery(Record):
    coupling: Literal["AC", "DC"]
    strategy: Literal["self_use", "peak", "schedule", "reserve"]
    capacity_kwh: Positive
    initial_kwh: float = Field(ge=0)
    reserve_kwh: float = Field(ge=0)
    charge_kw: Positive
    discharge_kw: Positive
    charge_efficiency: Efficiency
    discharge_efficiency: Efficiency
    backup: bool
    peak_kw: float = Field(ge=0)
    # The battery inverter forms the island. Below this energy it stops, and the solar inverter stops with it.
    island_min_kwh: float = Field(ge=0, default=0)
    # Largest load of an island. Left out, only the power of battery and sun limits it, and the result says so.
    island_kw: Positive | None = None
    discharge_hours: list[Annotated[int, Field(ge=0, le=23)]]

    @model_validator(mode="after")
    def checks(self):
        if (
            max(self.initial_kwh, self.reserve_kwh, self.island_min_kwh)
            > self.capacity_kwh
        ):
            raise ValueError("Initial, reserve or island energy exceeds capacity")
        if self.strategy == "schedule" and not self.discharge_hours:
            raise ValueError("Select scheduled discharge hours")
        if self.strategy == "reserve" and not self.backup:
            raise ValueError("Reserve dispatch requires backup capability")
        return self


class Storage:
    def __init__(self, battery, timezone):
        self.b = battery
        self.zone = ZoneInfo(timezone)
        self.initial = battery.initial_kwh
        self.pv = 0.0

    def step(self, net, row, d):
        b = self.b
        h = row.hours
        opening = self.initial + self.pv
        grid = row.grid
        # Solar inverters follow a voltage. In an outage only a battery with energy left can make one.
        least = max(b.island_min_kwh, 1e-6 * b.capacity_kwh)
        active = grid or (b.backup and opening > least)
        dc = b.coupling == "DC"
        to_meter = d.efficiency * (1 - d.transformer_loss)
        if dc and not to_meter:
            raise ValueError("DC coupling needs nonzero delivery efficiency")
        demand = row.demand_kw
        aux = d.auxiliary_kw if active else 0.0
        reachable = demand
        if not grid and b.island_kw is not None:
            reachable = min(demand, max(0.0, b.island_kw - aux))
        need = reachable + aux
        # DC charging intercepts surplus before clipping. AC charging is at the meter.
        free = max(0.0, b.capacity_kwh - opening) / (b.charge_efficiency * h)
        room = min(b.charge_kw, free)
        surplus = (
            max(0.0, net - min(need / to_meter, d.ac_kw / d.efficiency))
            if dc and active
            else 0.0
        )
        charge_dc = min(room, surplus)
        available = net - charge_dc
        ac = min(d.ac_kw, available * d.efficiency)
        supply = ac * (1 - d.transformer_loss) if active else 0.0
        charge_ac = 0.0 if dc else min(room, max(0.0, supply - need))
        charge = charge_ac + charge_dc
        target = max(0.0, need - supply)
        if grid:
            if b.strategy == "peak":
                target = max(0.0, target - b.peak_kw)
            elif b.strategy == "reserve" or (
                b.strategy == "schedule"
                and row.start.astimezone(self.zone).hour not in b.discharge_hours
            ):
                target = 0.0
        floor = b.reserve_kwh if grid else b.island_min_kwh
        available_kw = max(0.0, opening - floor) * b.discharge_efficiency / h
        factor = to_meter if dc else 1.0
        discharge = (
            min(b.discharge_kw, available_kw, target / factor)
            if active and not charge
            else 0.0
        )
        if dc:
            discharge = min(discharge, max(0.0, d.ac_kw - ac) / d.efficiency)
        delivered = discharge * factor
        consumed = discharge * h / b.discharge_efficiency
        from_initial = min(consumed, self.initial)
        self.initial -= from_initial
        self.pv = (
            max(0.0, self.pv - (consumed - from_initial))
            + charge * b.charge_efficiency * h
        )
        balance = supply + delivered - charge_ac
        served = demand if grid else min(reachable, max(0.0, balance - aux))
        actual_aux = aux if grid else min(aux, balance)
        residual = balance - served - actual_aux
        limit = d.export_limit * (d.pf if d.limit_unit == "kVA" else 1) if grid else 0.0
        export = min(limit, max(0.0, residual))
        imported = max(0.0, -residual) if grid else 0.0
        power = {
            "conversion": available * (1 - d.efficiency),
            "clipping": max(0.0, available * d.efficiency - ac),
            "ac": ac,
            "transformer": ac * d.transformer_loss if active else 0.0,
            "outage_loss": 0.0 if active else ac,
            "auxiliary": actual_aux,
            "demand": demand,
            "served": served,
            "unmet": demand - served,
            "critical_unmet": max(0.0, row.critical_kw - served),
            "grid_import": imported,
            "grid_export": export,
            "curtailed": max(0.0, residual - export),
            "imports_avoided": (demand if grid else 0.0) - imported,
            "self_use": min(served, max(0.0, supply - actual_aux)),
            "charge_dc": charge_dc,
            "charge_ac": charge_ac,
            "discharge": discharge,
            "battery_to_meter": delivered,
            "discharge_path_loss": discharge - delivered,
            "battery_loss": charge * (1 - b.charge_efficiency)
            + discharge * (1 / b.discharge_efficiency - 1),
        }
        state = {
            "opening_kwh": opening,
            "closing_kwh": self.initial + self.pv,
            "initial_remaining_kwh": self.initial,
            "solar_remaining_kwh": self.pv,
            "island_h": h if active and not grid else 0.0,
        }
        return power, state
