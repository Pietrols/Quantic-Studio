"""Zero-sequence network: which way current to earth can flow (CC-12).

Every element becomes one small admittance matrix between its own terminals. A
transformer is drawn as a star in its rated per unit, one leg per winding:

    YN with an earthed star point   leg goes to its terminal, with 3 Zn in series
    D                               leg goes to earth: the current circulates in the delta
    Y, or an isolated star point    leg is open

The factor 3 appears because three equal phase currents meet in the neutral. The inner
star node is then eliminated, so connections such as YNd, Dyn and YNyn need no table.
"""
from dataclasses import dataclass, field

import numpy as np
from qe_core.power import windings

from qe_power.native.core.equipment import clock_degrees, need, resolve, star_legs, tap_changer


@dataclass
class ZeroPart:
    element: str
    kind: str
    nodes: list[int]
    sides: list[str]
    y: np.ndarray | None = None
    to_earth: bool = False  # carries current to earth other than cable charging
    charging: bool | None = None  # lines only: is b0 known?
    missing: str = ""  # why this part cannot be used; matters only when a fault can see it
    joined: list[int] = field(default_factory=list)  # nodes that belong to one zero-sequence network through it


def _same(z):
    return z


def _neutral(row, side, zbase):
    """3 Zn in per unit, or None for an isolated star point."""
    point = row.get(side)
    if point is None:
        raise ValueError(f"Missing {side}")
    if point["earthing"] == "isolated":
        return None
    return 3 * complex(point.get("r_ohm", 0), point.get("x_ohm", 0)) / zbase


def _polarity(vector_group, winding_count):
    """Zero sequence keeps or reverses its sign; clock numbers 2, 6 and 10 reverse a star-star pair."""
    return [1, *(-1 if hour % 4 == 2 else 1 for hour in (round(a / 30) for a in clock_degrees(vector_group, winding_count - 1)))]


def _reduce(legs, magnetising):
    """legs: (z in rated per unit, ratio) to a terminal, or (z, None) to earth. Eliminates the inner node."""
    size = sum(ratio is not None for _, ratio in legs)
    full, k = np.zeros((size + 1, size + 1), dtype=complex), 0
    for z, ratio in legs:
        if z == 0:
            raise ValueError("A zero winding impedance in the zero-sequence star cannot be solved")
        full[-1, -1] += 1 / z
        if ratio is not None:
            full[k, k] = 1 / z / ratio ** 2
            full[k, -1] = full[-1, k] = -1 / z / ratio
            k += 1
    if magnetising:
        full[-1, -1] += 1 / magnetising
    return full[:-1, :-1] - np.outer(full[:-1, -1], full[-1, :-1]) / full[-1, -1]


def _transformer(part, row, data, snapshot, sq):
    sides, base = part.sides, snapshot.base_mva
    three = len(sides) == 3
    group, = need(data, "vector_group")
    connection = windings(group)
    if len(connection) != len(sides):
        raise ValueError(f"Vector group {group} does not fit a transformer with {len(sides)} windings")
    part.joined = [n for n, winding in zip(part.nodes, connection, strict=True) if winding.endswith("N")]
    nominal = [float(snapshot.nominal_kv[n]) for n in part.nodes]
    earthed = {}
    for k, winding in enumerate(connection):
        if winding.endswith("N"):
            point = _neutral(row, f"neutral_{sides[k]}", nominal[k] ** 2 / base)
            if point is not None:
                earthed[k] = sq(point)
    part.joined = [part.nodes[k] for k in earthed]
    if not earthed:
        return
    rated = need(data, *(f"vn_{s}_kv" for s in sides))
    changer, position = tap_changer(data)
    ratios = [kv / nom * (changer.factor(position) if changer and changer.side == s else 1)
              for kv, nom, s in zip(rated, nominal, sides, strict=True)]
    magnetising = None
    if three:
        ratings = need(data, "sn_hv_mva", "sn_lv_mva", "sn_tv_mva")
        pairs = [complex(*need(data, f"r0_{p}_pu", f"x0_{p}_pu")) * base / min(ratings[a], ratings[b])
                 for p, a, b in (("hl", 0, 1), ("ht", 0, 2), ("lt", 1, 2))]
        own = [sq(z) for z in star_legs(pairs)]
    else:
        sn, uk0, ur0 = need(data, "sn_mva", "uk0_percent", "ur0_percent")
        z0 = sq(complex(ur0, (uk0 ** 2 - ur0 ** 2) ** 0.5) / 100 * base / sn)
        own = [z0 / 2, z0 / 2]
        if data.get("x0_magnetising_pu"):
            magnetising = sq(1j * data["x0_magnetising_pu"] * base / sn)
    zigzag = [k for k, w in enumerate(connection) if w == "ZN" and k in earthed]
    if zigzag:
        if three or len(earthed) > 1:
            raise ValueError(f"Zigzag winding in {group} is only supported beside a winding without an earthed neutral")
        k, = zigzag
        part.nodes, part.sides, part.to_earth = [part.nodes[k]], [sides[k]], True
        part.y = np.array([[1 / (z0 * ratios[k] ** 2 + earthed[k])]])
        return
    delta = "D" in connection
    if len(earthed) == 1 and not delta and magnetising is None:
        raise ValueError("Missing x0_magnetising_pu: with one earthed star point and no delta winding, the magnetising path sets the earth-fault current"
                         if not three else "One earthed star point without a delta winding is not supported for three windings")
    sign = _polarity(group, len(sides))
    legs = []
    for k in sorted(earthed):
        legs.append((own[k] + earthed[k] / ratios[k] ** 2, ratios[k] * sign[k]))
    legs += [(own[k], None) for k, w in enumerate(connection) if w == "D"]
    # A zero-sequence test with the delta closed already contains the magnetising path.
    part.y = _reduce(legs, None if delta else magnetising)
    part.to_earth = delta or magnetising is not None
    part.nodes, part.sides = [part.nodes[k] for k in sorted(earthed)], [sides[k] for k in sorted(earthed)]


def _line(part, data, snapshot, sq):
    parallel = data.get("parallel", 1)
    if data.get("r_pu") is not None:
        z, charge = complex(*need(data, "r0_pu", "x0_pu")), data.get("b0_pu")
    else:
        zbase = float(snapshot.nominal_kv[part.nodes[0]]) ** 2 / snapshot.base_mva
        z = complex(*need(data, "r0_ohm_per_km", "x0_ohm_per_km")) * data["length_km"] / zbase
        charge = data.get("b0_us_per_km")
        charge = None if charge is None else charge * 1e-6 * data["length_km"] * zbase
    if z == 0:
        raise ValueError("Zero-sequence series impedance is zero")
    z, charge = sq(z), None if charge is None else sq(1j * charge).imag
    part.charging = charge is not None
    y, half = parallel / z, 0.5j * parallel * (charge or 0)
    part.y = np.array([[y + half, -y], [-y, y + half]])


def _in_service(model, snapshot, kind, sides):
    for row in model.get(kind, []):
        nodes = [snapshot.terminal_to_node.get(row[s]["terminal"]) for s in sides]
        if not row.get("out_of_service") and None not in nodes:
            yield row, nodes


def zero_parts(model, snapshot, sources, case, sq=_same):
    """sq changes every impedance on its way in; the equivalent frequency method uses it to scale reactances."""
    parts, base = [], snapshot.base_mva
    impedance = {s.id: s.z1 for s in sources}

    def add(kind, row, nodes, sides, build):
        part = ZeroPart(row["id"], kind, list(nodes), list(sides), joined=list(nodes))
        try:
            build(part)
        except (ValueError, ZeroDivisionError) as exc:
            part.missing, part.y = str(exc), None
        parts.append(part)

    def shunt(z):
        def build(part):
            part.y, part.to_earth = np.array([[1 / sq(z())]]), True
        return build

    for row, nodes in _in_service(model, snapshot, "lines", ("from", "to")):
        add("lines", row, nodes, ("from", "to"), lambda p, row=row: _line(p, resolve(model, "lines", row), snapshot, sq))
    for row, nodes in _in_service(model, snapshot, "series_reactors", ("from", "to")):
        y = float(snapshot.nominal_kv[nodes[0]]) ** 2 / base / sq(complex(row["r_ohm"], row["x_ohm"]))
        add("series_reactors", row, nodes, ("from", "to"), lambda p, y=y: setattr(p, "y", np.array([[y, -y], [-y, y]])))
    for kind, sides in (("transformers_2w", ("hv", "lv")), ("transformers_3w", ("hv", "lv", "tv"))):
        for row, nodes in _in_service(model, snapshot, kind, sides):
            add(kind, row, nodes, sides, lambda p, kind=kind, row=row: _transformer(p, row, resolve(model, kind, row), snapshot, sq))
    for row, nodes in _in_service(model, snapshot, "external_grids", ("bus",)):
        def grid(row=row):
            x, r = need(row, f"x0x1_{case}", f"r0x0_{case}")
            x0 = x * impedance[row["id"]].imag
            return complex(r * x0, x0)
        add("external_grids", row, nodes, ("bus",), shunt(grid))
    for row, nodes in _in_service(model, snapshot, "synchronous_machines", ("bus",)):
        zbase = float(snapshot.nominal_kv[nodes[0]]) ** 2 / base
        point = row.get("neutral")
        if point and point["earthing"] == "isolated":
            continue

        def machine(row=row, zbase=zbase):
            earth = _neutral(row, "neutral", zbase)
            data = resolve(model, "synchronous_machines", row)
            x, sn, vn = need(data, "x0_pu", "sn_mva", "vn_kv")
            return complex(data.get("rdss_ohm") or 0, x * vn ** 2 / sn) / zbase + earth
        add("synchronous_machines", row, nodes, ("bus",), shunt(machine))
    for row, nodes in _in_service(model, snapshot, "earthing_transformers", ("bus",)):
        if row["neutral"]["earthing"] == "isolated":
            continue
        zbase = float(snapshot.nominal_kv[nodes[0]]) ** 2 / base
        add("earthing_transformers", row, nodes, ("bus",), shunt(
            lambda row=row, zbase=zbase: complex(row["r0_ohm"], row["x0_ohm"]) / zbase + _neutral(row, "neutral", zbase)))
    return parts
