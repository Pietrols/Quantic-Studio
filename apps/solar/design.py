"""Isolated proposal. No writes to shared CC-5 project files."""

import math
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .iv import IV
from .layout import Polygon
from .lifetime import Life, Tariff, Uncertainty
from .optics import Optics
from .resources import Record, Resource
from .specialist import Island
from .storage import Battery

Positive = Annotated[float, Field(gt=0)]
Nonnegative = Annotated[float, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1)]
Key = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]


class Rect(Record):
    x: Nonnegative
    y: Nonnegative
    width: Positive
    depth: Positive

    def overlaps(self, other):
        return (
            self.x < other.x + other.width
            and other.x < self.x + self.width
            and self.y < other.y + other.depth
            and other.y < self.y + self.depth
        )


class String(Rect):
    id: Key
    mppt: Key
    modules: int = Field(gt=0, le=1000)
    tilt: float = Field(ge=0, le=90)
    azimuth: float = Field(ge=0, lt=360)
    route_m: Nonnegative
    rise_m: Nonnegative


class Design(Record):
    variant: Key
    name: str
    source: str
    meter: Key
    inverter: Key
    module_type: Key
    width_m: Positive
    depth_m: Positive
    setback_m: Nonnegative
    boundary: Polygon | None = None
    polygon_exclusions: list[Polygon] = Field(default_factory=list, max_length=30)
    exclusions: list[Rect] = Field(max_length=100)
    strings: list[String] = Field(min_length=1, max_length=100)
    module_w: Positive
    gamma_per_c: float = Field(le=0)
    noct_c: Positive
    transient: bool = False
    time_constant_s: Nonnegative = 0
    initial_cell_c: float | None = None
    beam_modifier: Fraction = 1
    iam: Literal["constant", "physical"] = "constant"
    spectral_modifier: Fraction = 1
    cold_voc_v: Positive
    cold_vmp_v: Positive
    hot_vmp_v: Positive
    # Cell temperatures that belong to the voltages above. Without them the voltage check is incomplete and the result says so.
    cold_design_c: float | None = None
    hot_design_c: float | None = None
    max_string_a: Positive
    max_v: Positive
    mppt_min_v: Positive
    mppt_max_v: Positive
    mppt_max_a: Positive
    inputs: int = Field(gt=0)
    ac_kw: Positive
    efficiency: float = Field(gt=0, le=1)
    soiling: Fraction
    ohm_per_m: Nonnegative
    operating_vmp_v: Positive
    ac_route_m: Nonnegative = 0
    ac_ohm_per_m: Nonnegative = 0
    ac_line_voltage_v: Positive | None = None
    transformer_idle_kw: Nonnegative = 0
    transformer_loss: Fraction
    auxiliary_kw: Nonnegative
    export_limit: Nonnegative
    limit_unit: Literal["kW", "kVA"]
    pf: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_plant(self):
        if self.iam == "physical" and self.beam_modifier != 1:
            raise ValueError(
                "The physical incidence-angle model replaces the constant beam modifier. Set the modifier to 1"
            )
        if (
            None not in (self.cold_design_c, self.hot_design_c)
            and self.cold_design_c >= self.hot_design_c
        ):
            raise ValueError("The cold design temperature must be below the hot one")
        if self.ac_route_m and (
            self.ac_line_voltage_v is None or not self.ac_ohm_per_m
        ):
            raise ValueError(
                "AC route needs line voltage and positive conductor resistance per metre"
            )
        if self.transient and (not self.time_constant_s or self.initial_cell_c is None):
            raise ValueError(
                "Transient mode needs a positive time constant and initial cell temperature"
            )
        for polygon in (
            [self.boundary] if self.boundary else []
        ) + self.polygon_exclusions:
            if not all(
                0 <= x <= self.width_m and 0 <= y <= self.depth_m
                for x, y in polygon.points
            ):
                raise ValueError("Polygon outside site bounds")
        for rect in self.exclusions:
            if rect.x + rect.width > self.width_m or rect.y + rect.depth > self.depth_m:
                raise ValueError("Exclusion extends beyond the site")
        if (
            not self.hot_vmp_v
            <= self.operating_vmp_v
            <= self.cold_vmp_v
            < self.cold_voc_v
        ):
            raise ValueError("Check hot, operating, cold and open-circuit voltages")
        if not self.mppt_min_v < self.mppt_max_v <= self.max_v:
            raise ValueError("Invalid MPPT range")
        if len({s.id for s in self.strings}) != len(self.strings):
            raise ValueError("Duplicate string ID")
        groups = {}
        for i, s in enumerate(self.strings):

            def require(ok, reason, s=s):
                if not ok:
                    raise ValueError(f"{s.id}: {reason}")

            m = self.setback_m
            require(
                s.x >= m
                and s.y >= m
                and s.x + s.width <= self.width_m - m
                and s.y + s.depth <= self.depth_m - m,
                "Outside site setback",
            )
            require(
                not any(s.overlaps(o) for o in self.exclusions + self.strings[:i]),
                "Overlap",
            )
            require(
                self.boundary is None or self.boundary.contains(s),
                "Outside polygon boundary",
            )
            require(
                self.boundary is None or self.boundary.clearance(s) >= m - 1e-9,
                "Outside polygon setback",
            )
            require(
                not any(p.conflicts(s) for p in self.polygon_exclusions),
                "Polygon exclusion overlap",
            )
            require(
                s.modules * self.cold_voc_v <= self.max_v,
                "Cold Voc exceeds inverter maximum",
            )
            require(
                s.modules * self.hot_vmp_v >= self.mppt_min_v,
                "Hot Vmp below MPPT minimum",
            )
            require(
                s.modules * self.cold_vmp_v <= self.mppt_max_v,
                "Cold Vmp exceeds MPPT maximum",
            )
            group = groups.setdefault(s.mppt, [])
            require(
                all(a.modules == s.modules for a in group),
                "Unequal series counts on MPPT",
            )
            group.append(s)
            require(
                len(group) * self.max_string_a <= self.mppt_max_a,
                "MPPT current exceeded",
            )
        if len(groups) > self.inputs:
            raise ValueError("Too many independent MPPT groups")
        return self


class Study(Record):
    version: Literal["solar-4.0"]
    resource: Resource
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    altitude_m: float
    pressure_pa: Positive
    delta_t_s: float
    refraction_deg: Nonnegative
    albedo: Fraction
    design: Design
    optics: Optics | None = None
    iv: IV | None = None
    battery: Battery | None = None
    tariff: Tariff | None = None
    life: Life | None = None
    uncertainty: Uncertainty | None = None
    island: Island | None = None

    @model_validator(mode="after")
    def check_modes(self):
        if self.iv and self.iv.voltages_v[-1] > self.design.cold_voc_v:
            raise ValueError(
                "IV grid maximum exceeds supplied cold open-circuit rating"
            )
        if self.iv and len({s.mppt for s in self.design.strings}) != len(
            self.design.strings
        ):
            raise ValueError("Tabulated IV requires one string per MPPT")
        c = self.optics
        if c and c.regular_level_rows and not c.tracking:
            for s in self.design.strings:
                if c.height_m <= c.chord_m / 2 * math.sin(math.radians(s.tilt)):
                    raise ValueError(
                        f"{s.id}: the lower edge of a row {c.chord_m:g} m deep, tilted {s.tilt:g} degrees with its middle at {c.height_m:g} m, is in the ground"
                    )
        if self.battery and (self.design.ac_route_m or self.design.transformer_idle_kw):
            raise ValueError(
                "Detailed AC feeder and idle transformer losses are supported only without storage"
            )
        if self.island and self.battery:
            raise ValueError(
                "Standalone comparison requires a variant without a battery"
            )
        return self
