"""Values straight from pvlib for the tests, so that no test imports it past this folder."""
from pathlib import Path

import numpy as np
import pvlib

DATA = Path(pvlib.__file__).parent / "data"


def height(times, latitude, longitude):
    return pvlib.solarposition.get_solarposition(times, latitude, longitude)["elevation"].to_numpy()


def endless_rows(sun_height, sun_bearing, tilt, width, pitch):
    """(shaded part of endless rows that look north, whether the light meets their front)."""
    zenith = 90 - np.asarray(sun_height)
    lit = pvlib.irradiance.aoi_projection(tilt, 0, zenith, sun_bearing) > 0.05
    shaded = pvlib.shading.shaded_fraction1d(zenith, sun_bearing, axis_azimuth=90, shaded_row_rotation=-tilt, collector_width=width, pitch=pitch, axis_tilt=0, surface_to_axis_offset=0, cross_axis_slope=0)
    return np.asarray(shaded), np.asarray(lit)
