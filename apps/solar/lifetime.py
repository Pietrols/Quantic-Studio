"""Explicit scenario inputs only. No built-in prices, yield assumptions or uncertainty percentages."""

import math
from datetime import UTC, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import numpy as np
from pydantic import Field, model_validator

from .resources import Record
from .storage import Storage

Cost = Annotated[float, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1)]


class Tariff(Record):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    import_rate: Cost
    peak_rate: Cost
    peak_hours: list[Annotated[int, Field(ge=0, le=23)]]
    export_credit: Cost
    monthly_per_kw: Cost
    capital: Cost
    annual_maintenance: Cost
    replacement_year: int = Field(ge=0)
    replacement_cost: Cost
    discount_rate: Cost


class Life(Record):
    years: int = Field(ge=1, le=50)
    degradation: Fraction
    dispersion: Fraction
    seed: int = Field(ge=0)
    module_replacement_year: int = Field(ge=0)
    maintenance_hours: list[Annotated[int, Field(ge=0, le=23)]]

    @model_validator(mode="after")
    def bounds(self):
        if self.dispersion > min(self.degradation, 1 - self.degradation):
            raise ValueError("Degradation range must stay within zero and one")
        if self.module_replacement_year > self.years:
            raise ValueError("Module replacement outside study")
        return self


class Uncertainty(Record):
    source: str
    horizon: Literal["annual", "long_term_mean"]
    # Co-sampled relative deviations preserve dependency, each row equally probable.
    joint_samples: list[tuple[float, float, float, float]] = Field(
        min_length=2, max_length=10000
    )

    def evaluate(self, annual):
        if annual is None:
            raise ValueError(
                "Exceedance analysis requires complete local annual coverage"
            )
        if any(v < -1 for row in self.joint_samples for v in row):
            raise ValueError("Relative adjustment below -100 percent")
        samples = sorted(
            annual * math.prod(1 + v for v in row) for row in self.joint_samples
        )
        # Largest output reached or exceeded in at least the specified share of trials.
        return {
            "horizon": self.horizon,
            "sample_count": len(samples),
            "source": self.source,
            "p50_kwh": samples[len(samples) // 2],
            "p90_kwh": samples[len(samples) // 10],
        }


def bill(tariff, rows, powers, zone):
    """Marginal energy and monthly demand charges. Split at local hourly boundaries."""
    baseline = cost = credit = 0.0
    peaks = {}
    for row, p in zip(rows, powers, strict=True):
        t = row.start
        while t < row.end:
            local = t.astimezone(zone)
            boundary = (
                local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            ).astimezone(UTC)
            end = min(row.end, boundary)
            h = (end - t).total_seconds() / 3600
            rate = (
                tariff.peak_rate
                if local.hour in tariff.peak_hours
                else tariff.import_rate
            )
            reference = p["demand"] if row.grid else 0.0
            baseline += h * rate * reference
            cost += h * rate * p["grid_import"]
            credit += h * tariff.export_credit * p["grid_export"]
            month = local.strftime("%Y-%m")
            a, b = peaks.get(month, (0.0, 0.0))
            peaks[month] = (max(a, reference), max(b, p["grid_import"]))
            t = end
    before = sum(a for a, b in peaks.values()) * tariff.monthly_per_kw
    after = sum(b for a, b in peaks.values()) * tariff.monthly_per_kw
    return {
        "currency": tariff.currency,
        "before": baseline + before,
        "import_energy": cost,
        "export_credit": credit,
        "demand_charge": after,
        "after": cost + after - credit,
        "savings": baseline + before - cost - after + credit,
        "peaks_kw": peaks,
    }


def evaluate(study, rows, output, annual, progress, dispatch):
    zone = ZoneInfo(study.resource.timezone)
    t, life = study.tariff, study.life
    answer = {}
    if t:
        answer["bill"] = bill(t, rows, (r["kw"] for r in output), zone)
    if study.uncertainty:
        answer["uncertainty"] = study.uncertainty.evaluate(annual)
    if not life:
        return answer
    if annual is None:
        raise ValueError(
            "Lifetime projection requires one complete local calendar year"
        )
    if t and t.replacement_year > life.years:
        raise ValueError("Cost replacement outside study")
    d = study.design
    rng = np.random.default_rng(life.seed)
    ids = sorted(output[0]["strings"])
    rates = rng.uniform(
        life.degradation - life.dispersion, life.degradation + life.dispersion, len(ids)
    )
    dc = np.array([[r["strings"][s]["dc_w"] for s in ids] for r in output]) / 1000
    wire = np.array([[r["strings"][s]["wire_w"] for s in ids] for r in output]) / 1000
    off = [r.start.astimezone(zone).hour in life.maintenance_hours for r in rows]
    storage = Storage(study.battery, study.resource.timezone) if study.battery else None
    years = []
    npv = -t.capital if t else None
    for year in range(1, life.years + 1):
        progress(len(rows) + year - 1, len(rows) + life.years)
        age = year - (
            life.module_replacement_year
            if 0 < life.module_replacement_year <= year
            else 1
        )
        scales = (1 - rates) ** age
        net = np.sum(dc * scales - wire * scales**2, axis=1)
        net[off] = 0
        ledger = []
        for r, value in zip(rows, net, strict=True):
            power = float(value)
            if storage:
                values, _ = storage.step(power, r, d)
            else:
                ac = min(d.ac_kw, power * d.efficiency)
                values = dispatch(ac, r.demand_kw, r.critical_kw, r.grid, d) | {
                    "ac": ac
                }
            ledger.append(values)
        record = {
            "year": year,
            "ac_kwh": math.fsum(
                p["ac"] * r.hours for p, r in zip(ledger, rows, strict=True)
            ),
        }
        if t:
            charges = bill(t, rows, ledger, zone)
            cash = (
                charges["savings"]
                - t.annual_maintenance
                - (t.replacement_cost if year == t.replacement_year else 0)
            )
            npv += cash / (1 + t.discount_rate) ** year
            record.update(cash=cash, npv=npv)
        years.append(record)
    answer["projection"] = {
        "years": years,
        "npv": npv,
        "annual_string_rates": dict(zip(ids, rates.tolist(), strict=True)),
    }
    return answer
