"""Operating times of overcurrent devices.

IEC 60255 curves: t = TMS k / (Ir^p - 1). North American curves: t = TD / 7 (A / (Ir^p - 1) + B). Ir = I / Is.
Constants: Alstom Grid, Network Protection and Automation Guide (May 2011), Tables 9.1 and 9.2, printed page 9-4,
read on the page image. The time dial of the second group is divided by 7 there, so a dial of 7 gives the bare curve.
"""
IEC = {"iec_standard_inverse": (0.14, 0.02), "iec_very_inverse": (13.5, 1), "iec_extremely_inverse": (80, 2), "iec_long_time": (120, 1)}
IEEE = {"ieee_moderately_inverse": (0.0515, 0.02, 0.114), "ieee_very_inverse": (19.61, 2, 0.491), "ieee_extremely_inverse": (28.2, 2, 0.1217)}


def operating_time(device, amperes):
    """Relay time in seconds, without the breaker. None below the setting current: the device never operates."""
    if device["instantaneous_a"] is not None and amperes >= device["instantaneous_a"]:
        return 0.0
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
