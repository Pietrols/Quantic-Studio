"""What feeds a fault: grids, machines, motors and converters, in every sequence.

Grids, machines and motors are a voltage behind an impedance. A converter limits its
current, so it is a current source. Missing data stops the study and names the field,
because a source that is left out silently makes the calculated current too low.
"""
import math
from dataclasses import dataclass

from qe_core.validation import Outcome, diagnostic

from qe_power.native.core.equipment import need, resolve

from .iec60909 import fictitious_resistance


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    node: int
    terminal: str
    z1: complex | None  # None for a converter
    z2: complex | None = None
    current_pu: float = 0.0
    rated_ka: float | None = None
    mw_per_pole_pair: float | None = None
    r_peak: float | None = None  # IEC 60909: resistance of a generator for the peak current


def _grid(row, case, voltage_pu, base, unbalanced):
    """|Z1| = V base / S, so a fault at the grid's own terminal gives the declared fault level."""
    level, rx = need(row, f"s_sc_{case}_mva", f"rx_{case}")
    x = voltage_pu * base / level / math.hypot(1, rx)
    z1 = complex(rx * x, x)
    return z1, z1 * need(row, f"x2x1_{case}")[0] if unbalanced else None


def _machine(data, factor, unbalanced):
    """factor turns ohms on the machine rating into per unit of the study."""
    sn, vn, x = need(data, "sn_mva", "vn_kv", "xdss_pu")
    rated = vn ** 2 / sn
    r = data.get("rdss_ohm") or 0
    return complex(r, x * rated) * factor, complex(r, need(data, "x2_pu")[0] * rated) * factor if unbalanced else None


def _motor(data, factor):
    """Locked-rotor impedance |Z| = Ur^2 / (Sr k), with k = locked-rotor over rated current.

    The rotor turns against the negative-sequence field at nearly twice synchronous speed,
    where its impedance is close to the locked-rotor value, so Z2 = Z1.
    """
    ratio, rx, vn = need(data, "locked_rotor_current_ratio", "locked_rotor_rx", "vn_kv")
    sn = data.get("sn_mva")
    if sn is None:
        p, efficiency, cos_phi = need(data, "rated_p_mw", "rated_efficiency", "cos_phi")
        sn = p / efficiency / cos_phi
    x = vn ** 2 / sn / ratio / math.hypot(1, rx)
    z = complex(rx * x, x) * factor
    return z, z


def _rating(kind, data, factor):
    """What the decay factors of IEC 60909 need to know about a machine."""
    vn, sn = data["vn_kv"], data.get("sn_mva")
    if kind == "synchronous_machines":
        x = data["xdss_pu"] * vn ** 2 / sn
        return {"rated_ka": sn / math.sqrt(3) / vn, "r_peak": fictitious_resistance(vn, sn) * x * factor}
    if sn is None:
        sn = data["rated_p_mw"] / data["rated_efficiency"] / data["cos_phi"]
    known = data.get("rated_p_mw") and data.get("pole_pairs")
    return {"rated_ka": sn / math.sqrt(3) / vn, "mw_per_pole_pair": data["rated_p_mw"] / data["pole_pairs"] if known else None}


def sources_of(model, snapshot, case, voltage_at, unbalanced):
    """Every source in service. For the minimum current, motors and converters are left out on purpose."""
    found, errors = [], []
    kinds = ["external_grids", "synchronous_machines"]
    if case == "max":
        kinds += ["asynchronous_machines", "static_generators"]
    base = snapshot.base_mva
    for kind in kinds:
        for row in model[kind]:
            terminal = row["bus"]["terminal"]
            node = snapshot.terminal_to_node.get(terminal)
            if node is None or row.get("out_of_service"):
                continue
            factor = base / float(snapshot.nominal_kv[node]) ** 2
            try:
                if kind == "static_generators":
                    limit, = need(row, "max_fault_current_pu")
                    current = limit * need(row, "sn_mva")[0] / base if limit else 0.0
                    found.append(Source(row["id"], kind, node, terminal, None, None, current))
                    continue
                rating = {}
                if kind == "external_grids":
                    z1, z2 = _grid(row, case, voltage_at(float(snapshot.nominal_kv[node])), base, unbalanced)
                else:
                    data = resolve(model, kind, row)
                    z1, z2 = _machine(data, factor, unbalanced) if kind == "synchronous_machines" else _motor(data, factor)
                    rating = _rating(kind, data, factor)
                if z1 == 0 or (unbalanced and z2 == 0):
                    raise ValueError("Zero source impedance gives an infinite fault current")
                found.append(Source(row["id"], kind, node, terminal, z1, z2 if unbalanced else z1, **rating))
            except (ValueError, ZeroDivisionError) as exc:
                errors.append(diagnostic("MISSING_FAULT_DATA", f"{row['id']}: {exc}. The fault study needs it", kind, row["id"], "short_circuit"))
    return Outcome(value=found, diagnostics=errors)
