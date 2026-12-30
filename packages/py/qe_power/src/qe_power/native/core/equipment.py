"""Equipment data to electrical parameters: types, nameplates, taps and winding shifts.

Everything here is on the equipment's own ratings; network.py converts to the
system base. Conventions declared by Quantic (docs/contracts/network-v1.md):
- a tap changer moves the rated voltage of its own winding, and the short-circuit
  impedance stays constant on the other winding;
- positive phase shift means the LV (or TV) side lags the HV side;
- three-winding pair impedances are on the smaller rating of the two windings.
"""
import math
import re
from dataclasses import dataclass

TYPE_KIND = {"lines": "line", "transformers_2w": "transformer_2w", "transformers_3w": "transformer_3w",
             "synchronous_machines": "synchronous_machine", "asynchronous_machines": "asynchronous_machine",
             "loads": "load"}
IDENTITY = {"id", "name", "description", "out_of_service"}


def resolve(model, kind, row):
    """Effective data of one element: type, then instance overrides, then its own fields.

    A direct element ignores types. A null override means the type value applies.
    """
    if row.get("model") == "direct" or not row.get("type_id"):
        return row
    group = row.get("type_kind", TYPE_KIND[kind])
    rated = next(t for t in model["types"][group] if t["id"] == row["type_id"])
    data = {k: v for k, v in rated.items() if k not in IDENTITY}
    data.update({k: v for k, v in (row.get("overrides") or {}).items() if v is not None})
    return {**data, **row}


IMPEDANCE = {
    "transformers_2w": ("uk_percent", "pcu_kw", "r_pu", "x_pu", "uk0_percent", "ur0_percent"),
    "transformers_3w": tuple(f"{part}{zero}_{pair}_pu" for pair in ("hl", "ht", "lt") for part in "rx" for zero in ("", "0")),
}


def flat(model, kind, row):
    """The element with its type written into it, so that its data can be changed on their own."""
    data = {k: v for k, v in resolve(model, kind, row).items() if k not in ("type_id", "type_kind", "overrides")}
    return data | {"model": "direct"} if "model" in data else data


WARM = ("r_ohm_per_km", "r_pu", "r0_ohm_per_km", "r0_pu")


def with_tolerance(model, sign, warm=None):
    """The network at the pessimistic end of its data (CC-17).

    sign +1: larger impedance, for load flow and the minimum fault current. sign -1: smaller impedance, for the maximum
    fault current. Resistance and reactance of a transformer change together, because the tolerance is given for the
    impedance voltage. warm: lines at their operating temperature, R = R20 (1 + 0.004 (theta - 20)), Kasikci p. 12;
    left out, this follows the sign. The result carries neither field any more, so a second call changes nothing.
    """
    result, warm = dict(model), sign > 0 if warm is None else warm

    def rebuilt(kind, field, factor_of, scaled):
        rows = []
        for row in model[kind]:
            value = resolve(model, kind, row).get(field)
            if value is None:
                rows.append(row)
                continue
            data, factor = flat(model, kind, row), factor_of(value)
            data.pop(field)
            rows.append(data | {f: data[f] * factor for f in scaled if data.get(f) is not None})
        return rows

    for kind, fields in IMPEDANCE.items():
        result[kind] = rebuilt(kind, "impedance_tolerance_percent", lambda percent: 1 + sign * percent / 100, fields)
    result["lines"] = rebuilt("lines", "operating_temperature_celsius", lambda theta: 1 + 0.004 * (theta - 20) if warm else 1.0, WARM)
    return result


def need(data, *fields):
    missing = [field for field in fields if data.get(field) is None]
    if missing:
        raise ValueError("Missing " + ", ".join(missing))
    return [data[field] for field in fields]


def clock_degrees(vector_group, windings):
    """Phase lag of each secondary from its clock number, 30 degrees per hour."""
    numbers = [int(n) for n in re.findall(r"\d+", vector_group)]
    if len(numbers) != windings or any(n > 11 for n in numbers):
        raise ValueError(f"Vector group {vector_group} needs {windings} clock number(s) from 0 to 11")
    return [30.0 * n for n in numbers]


def phase_shifts(data, fields):
    """Explicit shifts, or the vector group; both may be given if they agree."""
    explicit = [data.get(field) for field in fields]
    if not data.get("vector_group"):
        return [value or 0.0 for value in explicit]
    clock = clock_degrees(data["vector_group"], len(fields))
    for field, value, expected in zip(fields, explicit, clock, strict=True):
        if value is not None and abs((value - expected + 180) % 360 - 180) > 1e-9:
            raise ValueError(f"{field} disagrees with vector group {data['vector_group']}")
    return clock


def nameplate_impedance(data):
    """r and x per unit on the transformer rating.

    From the short-circuit test: |z| = uk/100, r = Pcu / Sn, x = sqrt(z^2 - r^2).
    """
    direct = data.get("r_pu") is not None and data.get("x_pu") is not None
    test = data.get("uk_percent") is not None and data.get("pcu_kw") is not None
    if direct == test:
        raise ValueError("Give either r_pu and x_pu, or uk_percent and pcu_kw")
    if direct:
        return complex(data["r_pu"], data["x_pu"])
    z = data["uk_percent"] / 100
    r = data["pcu_kw"] / 1000 / data["sn_mva"]
    if r > z:
        raise ValueError("pcu_kw gives a resistance above the uk_percent impedance")
    return complex(r, math.sqrt(z * z - r * r))


@dataclass(frozen=True)
class TapChanger:
    side: str
    step: float  # change of the winding voltage per position, per unit
    neutral: int
    low: int | None
    high: int | None

    def factor(self, position):
        return 1 + (position - self.neutral) * self.step


def tap_changer(data):
    """Return (changer, present position), or (None, None) when there is no tap data."""
    if data.get("tap_step_percent") is None:
        if data.get("tap_position") is not None or (data.get("tap_controller") or {}).get("enabled"):
            raise ValueError("Missing tap_step_percent for the tap changer")
        return None, None
    side, neutral = need(data, "tap_side", "tap_neutral")
    changer = TapChanger(side, data["tap_step_percent"] / 100, neutral, data.get("tap_min"), data.get("tap_max"))
    position = data.get("tap_position")
    position = neutral if position is None else position
    if not within(changer, position):
        raise ValueError(f"tap_position {position} is outside {changer.low} to {changer.high}")
    if changer.factor(position) <= 0:
        raise ValueError("Tap position gives a non-positive winding voltage")
    return changer, position


def within(changer, position):
    return (changer.low is None or position >= changer.low) and (changer.high is None or position <= changer.high)


def star_legs(pairs):
    """Star equivalent of three pair impedances on one common base.

    With Zhl = Zh + Zl, Zht = Zh + Zt and Zlt = Zl + Zt:
    Zh = (Zhl + Zht - Zlt) / 2 and cyclic. One leg is often slightly negative.
    """
    hl, ht, lt = pairs
    return (hl + ht - lt) / 2, (hl + lt - ht) / 2, (ht + lt - hl) / 2
