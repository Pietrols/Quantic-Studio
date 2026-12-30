"""Optional regular-row optics and finite obstruction ray tests in local metres."""

from typing import Annotated, Literal

import numpy as np
import pvlib
from pydantic import Field, model_validator

from .resources import Record

Positive = Annotated[float, Field(gt=0)]
Angle = Annotated[float, Field(ge=0, lt=360)]


class Obstacle(Record):
    east_m: float
    south_m: float
    width_m: Positive
    depth_m: Positive
    height_m: Positive


class Optics(Record):
    corrected_weather: bool
    horizon: list[tuple[Angle, Annotated[float, Field(ge=0, le=90)]]] = Field(
        max_length=360
    )
    obstacles: list[Obstacle] = Field(max_length=30)
    height_m: Positive
    pitch_m: Positive
    chord_m: Positive
    regular_level_rows: bool
    tracking: bool
    axis_azimuth: Angle
    stop_deg: float = Field(gt=0, le=90)
    backtrack: bool
    bifaciality: float = Field(ge=0, le=1)
    shade_model: Literal["area", "series", "optimiser"]
    substrings: int = Field(ge=1, le=12)
    optimiser_efficiency: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def check_geometry(self):
        if self.horizon and self.corrected_weather:
            raise ValueError("Horizon already applied in weather")
        if len({a for a, _ in self.horizon}) != len(self.horizon):
            raise ValueError("Repeated horizon azimuth")
        if (self.tracking or self.bifaciality) and not self.regular_level_rows:
            raise ValueError(
                "Regular level rows with pitch greater than chord required"
            )
        if self.regular_level_rows and self.pitch_m <= self.chord_m:
            raise ValueError(
                "Regular level rows with pitch greater than chord required"
            )
        if self.tracking and self.height_m <= self.chord_m / 2:
            raise ValueError("Insufficient axis clearance for full rotation")
        return self


def row_spacing(strings, c):
    """Smallest distance in metres between the middles of two rows that stand behind each other in the layout, or None.

    Footprints are parallel to the site axes, so only rows that face north, east, south or west can be measured.
    """
    found = []
    for i, a in enumerate(strings):
        for b in strings[:i]:
            facing = c.axis_azimuth + 90 if c.tracking else a.azimuth
            if facing % 90 or (
                not c.tracking and (a.azimuth, a.tilt) != (b.azimuth, b.tilt)
            ):
                continue
            north_south = facing % 180 == 0
            along, size, across, width = (
                ("y", "depth", "x", "width")
                if north_south
                else ("x", "width", "y", "depth")
            )
            overlap = min(
                getattr(a, across) + getattr(a, width),
                getattr(b, across) + getattr(b, width),
            ) - max(getattr(a, across), getattr(b, across))
            distance = abs(
                getattr(a, along)
                + getattr(a, size) / 2
                - getattr(b, along)
                - getattr(b, size) / 2
            )
            if overlap > 0 and distance > 0:
                found.append(distance)
    return min(found, default=None)


def obstructed(x, y, height, bearing, elevation, objects):
    """Test rays against vertical prisms using the intersection of three slabs."""
    az = np.deg2rad(bearing)
    blocked = np.zeros_like(elevation, dtype=bool)
    for obj in objects:
        if obj.height_m <= height:
            continue
        near = np.zeros_like(az)
        far = (obj.height_m - height) / np.tan(np.deg2rad(np.maximum(elevation, 1e-9)))
        for origin, direction, low, size in (
            (x, np.sin(az), obj.east_m, obj.width_m),
            (y, -np.cos(az), obj.south_m, obj.depth_m),
        ):
            parallel = np.abs(direction) < 1e-12
            step = np.where(parallel, 1.0, direction)
            t1, t2 = (low - origin) / step, (low + size - origin) / step
            near = np.maximum(near, np.where(parallel, 0, np.minimum(t1, t2)))
            far = np.minimum(
                far,
                np.where(
                    parallel,
                    np.where((origin >= low) & (origin <= low + size), np.inf, -1),
                    np.maximum(t1, t2),
                ),
            )
        blocked |= (near <= far) & (elevation > 0)
    return blocked


def bypass_power(fractions):
    """Ideal constant-voltage substrings. Each trial current bypasses weaker groups."""
    ordered = np.sort(fractions, axis=0)[::-1]
    return np.max(ordered * np.arange(1, len(ordered) + 1)[:, None], axis=0) / len(
        ordered
    )


def optics(s, c, zenith, az, ghi, dni, dhi, albedo):
    elevation = 90 - zenith
    mask = np.zeros_like(zenith, dtype=bool)
    if c and c.horizon:
        angles, heights = zip(*c.horizon, strict=True)
        mask = elevation <= np.interp(az, angles, heights, period=360)
    direct = np.where((elevation > 0) & ~mask, dni, 0.0)
    tilt, bearing = np.full_like(az, s.tilt), np.full_like(az, s.azimuth)
    rotation = np.zeros_like(az)
    if c and c.tracking:
        t = pvlib.tracking.singleaxis(
            zenith,
            az,
            axis_tilt=0,
            axis_azimuth=c.axis_azimuth,
            max_angle=c.stop_deg,
            backtrack=c.backtrack,
            gcr=c.chord_m / c.pitch_m,
            cross_axis_tilt=0,
        )
        tilt, bearing, rotation = (
            np.nan_to_num(t[k])
            for k in ("surface_tilt", "surface_azimuth", "tracker_theta")
        )
    rear = np.zeros_like(az)
    row_shade = np.zeros_like(az)
    if (
        c and c.regular_level_rows
    ):  # trackers and rear light need it too, see check_geometry
        result = pvlib.bifacial.infinite_sheds.get_irradiance(
            tilt,
            bearing,
            np.minimum(zenith, 89.999999),
            az,
            c.chord_m / c.pitch_m,
            c.height_m,
            c.pitch_m,
            ghi,
            dhi,
            direct,
            albedo,
            bifaciality=c.bifaciality,
            shade_factor=0,
            transmission_factor=0,
        )
        beam, sky, ground = (
            result["poa_front_" + k]
            for k in ("direct", "sky_diffuse", "ground_diffuse")
        )
        rear = result["poa_back"] * c.bifaciality
        row_shade = result["shaded_fraction_front"]
    else:
        beam = pvlib.irradiance.beam_component(tilt, bearing, zenith, az, direct)
        sky = pvlib.irradiance.isotropic(tilt, dhi)
        ground = pvlib.irradiance.get_ground_diffuse(tilt, ghi, albedo=albedo)
    available = beam + sky + ground + rear
    fraction = np.zeros_like(az)
    adjusted = available
    if c and c.obstacles:
        n = s.modules * c.substrings
        if n * len(az) > 2000000:
            raise ValueError("Split the obstruction study into smaller periods")
        shadow = np.array(
            [
                obstructed(
                    s.x + s.width * (j + 0.5) / n,
                    s.y + s.depth / 2,
                    c.height_m,
                    az,
                    elevation,
                    c.obstacles,
                )
                for j in range(n)
            ]
        )
        fraction = shadow.mean(axis=0)
        light = available - beam * shadow
        if c.shade_model == "series":
            adjusted = bypass_power(light)
        elif c.shade_model == "optimiser":
            adjusted = np.mean(
                [bypass_power(m) for m in np.split(light, s.modules)], axis=0
            )
        else:
            adjusted = light.mean(axis=0)
    beam = beam * (1 - fraction)
    return (
        beam,
        sky,
        ground,
        rear,
        {
            "sun_elevation_deg": elevation,
            "sun_azimuth_deg": az,
            "horizon_blocked": mask,
            "tracker_deg": rotation,
            "incidence_deg": pvlib.irradiance.aoi(tilt, bearing, zenith, az),
            "row_shade": row_shade,
            "near_shade": fraction,
            "mismatch_wm2": np.maximum(0.0, beam + sky + ground + rear - adjusted),
        },
    )
