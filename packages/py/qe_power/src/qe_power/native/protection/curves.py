"""Operating times of overcurrent devices.

IEC 60255 curves: t = TMS k / (Ir^p - 1). North American curves: t = TD / 7 (A / (Ir^p - 1) + B). Ir = I / Is.
Constants: Alstom Grid, Network Protection and Automation Guide (May 2011), Tables 9.1 and 9.2, printed page 9-4,
read on the page image. The time dial of the second group is divided by 7 there, so a dial of 7 gives the bare curve.
"""
from qe_core.studies.plant import time_on

IEC = {"iec_standard_inverse": (0.14, 0.02), "iec_very_inverse": (13.5, 1), "iec_extremely_inverse": (80, 2), "iec_long_time": (120, 1)}
IEEE = {"ieee_moderately_inverse": (0.0515, 0.02, 0.114), "ieee_very_inverse": (19.61, 2, 0.491), "ieee_extremely_inverse": (28.2, 2, 0.1217)}


def with_settings(device):
    """A curve of points starts at its first current. That is its setting for everything that asks for one."""
    stages = device | ({"pickup_a": device["points"][0]["amperes"], "time_setting": 1} if device["curve"] == "points" else {})
    earth = device.get("earth")
    return stages | ({"earth": with_settings(earth)} if earth and earth["curve"] == "points" else {})


def slowest_time(device, amperes):
    """The latest time at which the current has stopped or the relay has tripped: the slow edge of a fuse or band, else the curve itself."""
    return time_on(device["clearing_points"], amperes) if device.get("clearing_points") else operating_time(device, amperes)


def arcing_time(device, amperes):
    """What a fuse or band needs after its fast edge. None below the first point of the slow edge: nothing says that the current stops."""
    slow, fast = device.get("clearing_points"), operating_time(device, amperes)
    if not slow or fast is None:
        return 0.0
    cleared = time_on(slow, amperes)
    return None if cleared is None else max(cleared - fast, 0.0)


def operating_time(device, amperes):
    """Relay time in seconds, without the breaker. None below the setting current: the device never operates."""
    if device["instantaneous_a"] is not None and amperes >= device["instantaneous_a"]:
        return 0.0
    if device["curve"] == "points":
        return time_on(device["points"], amperes)
    ratio, setting, curve = amperes / device["pickup_a"], device["time_setting"], device["curve"]
    if ratio <= 1:
        return None
    if curve == "definite_time":
        return setting
    if curve in IEC:
        k, p = IEC[curve]
        return setting * k / (ratio ** p - 1)
    a, p, b = IEEE[curve]
    return setting / 7 * (a / (ratio ** p - 1) + b)
