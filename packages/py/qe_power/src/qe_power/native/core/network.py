"""Compile a network v1 study into per-unit arrays and assemble the sparse admittance."""
import math
from dataclasses import dataclass, replace

import numpy as np
from qe_core.power import apply_scenario
from qe_core.validation import Diagnostic, Outcome, diagnostic
from scipy.sparse import coo_matrix

from .equipment import (
    TapChanger,
    nameplate_impedance,
    need,
    phase_shifts,
    resolve,
    star_legs,
    tap_changer,
    with_tolerance,
)

CONNECTIONS = {
    "switches": ("from", "to"), "lines": ("from", "to"), "series_reactors": ("from", "to"),
    "transformers_2w": ("hv", "lv"), "transformers_3w": ("hv", "lv", "tv"),
    "loads": ("bus",), "shunts": ("bus",), "synchronous_machines": ("bus",),
    "asynchronous_machines": ("bus",), "static_generators": ("bus",), "external_grids": ("bus",),
}
# Voltage exponents of the constant-impedance, constant-current and constant-power parts.
LOAD_EXPONENT = {"constant_impedance": 2.0, "constant_current": 1.0, "constant_power": 0.0}


@dataclass(frozen=True)
class Branch:
    id: str
    i: int
    j: int
    stamp: tuple[complex, complex, complex, complex]
    dc_b: float | None = None
    shift_rad: float = 0.0
    series_z_pu: complex | None = None
    charge_b_pu: float = 0.0
    tap_ratio: float = 1.0
    rated_ka: tuple[float | None, float | None] = (None, None)
    element: str = ""  # equipment id; three legs share one three-winding transformer
    kind: str = "lines"


def pi_branch(identifier, i, j, z, charge=0.0, ratio=1.0, shift_rad=0.0, **extra):
    """Pi model with an ideal transformer of ratio * e^(j shift) on the i side."""
    if z == 0:
        raise ValueError("Zero series impedance; use a closed switch instead")
    y = 1 / z
    tap = ratio * np.exp(1j * shift_rad)
    diagonal = y + 0.5j * charge
    stamp = (diagonal / abs(tap) ** 2, -y / np.conj(tap), -y / tap, diagonal)
    return Branch(identifier, i, j, stamp, 1 / (z.imag * ratio) if z.imag else None,
                  math.remainder(shift_rad, 2 * math.pi), z, charge, ratio, **extra)


@dataclass(frozen=True)
class TapControl:
    """A transformer whose position an outer loop may change.

    branch_at() rebuilds the branch for a position. With the changer on the LV
    winding the impedance, referred to that winding, follows its voltage squared;
    physically the impedance is constant on the HV side. In a three-winding
    transformer only the leg with the changer moves. Its changer side is then
    "hv", because the winding sits on the i side of the leg and the ohms of the
    star are kept.
    """

    id: str
    node: int
    band: tuple[float, float]
    changer: TapChanger
    position: float  # whole steps, except for a continuous regulator
    neutral_z: complex
    neutral_ratio: float
    setpoint: float = 1.0
    continuous: bool = False  # a regulator without steps, controller mode "continuous"
    branch: str = ""  # id of the branch that carries the changer

    def branch_at(self, branch, position):
        z, ratio = apply_tap(self.neutral_z, self.neutral_ratio, self.changer, position)
        return pi_branch(branch.id, branch.i, branch.j, z, 0.0, ratio, branch.shift_rad,
                         rated_ka=branch.rated_ka, element=branch.element, kind=branch.kind)


@dataclass(frozen=True)
class ShuntBank:
    """A capacitor or reactor bank whose steps an outer loop may switch. y is the admittance of one step."""

    id: str
    bus: int
    node: int  # controlled node
    band: tuple[float, float]
    y: complex
    position: int
    high: int


def apply_tap(z, ratio, changer, position):
    if changer is None:
        return z, ratio
    factor = changer.factor(position)
    return (z, ratio * factor) if changer.side == "hv" else (z * factor ** 2, ratio / factor)


@dataclass(frozen=True)
class Snapshot:
    """Frozen study data. p and q are fixed injections, generation positive.

    load_terms holds voltage-dependent demand as (node, p0, p_exponent, q0,
    q_exponent), drawing p0 |V|^exponent with V per unit of the nominal voltage.
    q_low and q_high are the machine limits at voltage-controlled nodes. remote
    maps a generator node to the other node whose voltage it holds.
    """

    base_mva: float
    node_ids: tuple[str, ...]
    terminal_to_node: dict[str, int]
    nominal_kv: np.ndarray
    branches: tuple[Branch, ...]
    shunts: tuple[tuple[int, complex], ...]
    p: np.ndarray
    q: np.ndarray
    vm: np.ndarray
    va: np.ndarray
    kinds: tuple[str, ...]
    excluded: tuple[str, ...] = ()  # in-service equipment left out, each with a warning
    load_terms: tuple[tuple[int, float, float, float, float], ...] = ()
    q_low: np.ndarray | None = None
    q_high: np.ndarray | None = None
    generation: np.ndarray | None = None  # scheduled source P per node, for slack sharing
    grid_slack: tuple[bool, ...] = ()  # slack nodes held by an external grid
    remote: tuple[tuple[int, int], ...] = ()
    taps: tuple[TapControl, ...] = ()
    banks: tuple[ShuntBank, ...] = ()


def _select(model, grids):
    """Active terminals, active equipment per kind, and a warning per dropped element.

    Equipment wholly inside unselected grids is not part of the study and is
    skipped silently. Equipment that is in service but touches a terminal that is
    out of service, or that ties to an unselected grid, is disconnected at every
    side and named in a warning, because leaving it out can change the answer.
    """
    location = {r["id"]: r["grid_id"] for r in model["terminals"]}
    terminals = {r["id"]: r for r in model["terminals"] if r["grid_id"] in grids and not r.get("out_of_service")}
    active, warnings = {}, []
    for kind, sides in CONNECTIONS.items():
        active[kind] = []
        for row in model[kind]:
            ends = [row[side]["terminal"] for side in sides]
            if row.get("out_of_service") or not any(location[end] in grids for end in ends):
                continue
            missing = [end for end in ends if end not in terminals]
            if not missing:
                active[kind].append(row)
            elif kind != "switches" or row["closed"]:
                outside = any(location[end] not in grids for end in missing)
                reason = "a terminal in an unselected grid" if outside else "an out-of-service terminal"
                warnings.append(Diagnostic(
                    "ELEMENT_EXCLUDED", f"{row['id']} is left out of the study: it connects to {reason} ({', '.join(missing)})",
                    {"element_type": kind, "element_id": row["id"], "field": "terminal"}, "warning"))
    return terminals, active, warnings


def _merge_terminals(terminals, switches, fail):
    """Union-find over closed ideal switches. Returns node representatives and the map."""
    parent = {i: i for i in terminals}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for row in switches:
        if not row["closed"]:
            continue
        a, b = row["from"]["terminal"], row["to"]["terminal"]
        if terminals[a]["nominal_kv"] != terminals[b]["nominal_kv"]:
            fail("switches", row, "terminal", "Ideal switch cannot join unequal voltage bases")
        else:
            parent[root(b)] = root(a)
    nodes = list(dict.fromkeys(root(i) for i in terminals))
    index = {node: i for i, node in enumerate(nodes)}
    return nodes, {i: index[root(i)] for i in terminals}


def _line(row, data, i, j, nominal, base):
    if nominal[i] != nominal[j]:
        raise ValueError("Line voltage bases differ")
    parallel = data.get("parallel", 1)
    if data.get("r_pu") is not None:
        r, x = need(data, "r_pu", "x_pu")
        z, charge = complex(r, x), data.get("b_pu", 0)
    else:
        r, x = need(data, "r_ohm_per_km", "x_ohm_per_km")
        zbase = nominal[i] ** 2 / base
        z = complex(r, x) * data["length_km"] / zbase
        charge = (data.get("b_us_per_km") or 0) * 1e-6 * data["length_km"] * zbase
    rating = data.get("max_current_ka")
    rating = rating * parallel if rating else None
    return pi_branch(row["id"], i, j, z / parallel, charge * parallel,
                     rated_ka=(rating, rating), element=row["id"], kind="lines")


def _rated_ka(mva, kv):
    return mva / (math.sqrt(3) * kv)


def _transformer_2w(row, data, i, j, nominal, base):
    sn, vh, vl = need(data, "sn_mva", "vn_hv_kv", "vn_lv_kv")
    changer, position = tap_changer(data)
    # Refer the rated impedance from the LV rating to the system base and node voltage.
    z = nameplate_impedance(data) * base / sn * (vl / nominal[j]) ** 2
    ratio = (data.get("tap_ratio") or 1) * vh / vl * nominal[j] / nominal[i]
    (shift,) = phase_shifts(data, ["phase_shift_degree"])
    tapped = apply_tap(z, ratio, changer, position)
    branch = pi_branch(row["id"], i, j, tapped[0], 0.0, tapped[1], math.radians(shift),
                       rated_ka=(_rated_ka(sn, vh), _rated_ka(sn, vl)), element=row["id"], kind="transformers_2w")
    return branch, changer, position, z, ratio


def _transformer_3w(row, data, ends, star, nominal, base):
    """Three legs from the terminals to an internal star node on the rated HV base."""
    ratings = need(data, "sn_hv_mva", "sn_lv_mva", "sn_tv_mva")
    rated_kv = need(data, "vn_hv_kv", "vn_lv_kv", "vn_tv_kv")
    pairs = []
    for name, a, b in (("hl", 0, 1), ("ht", 0, 2), ("lt", 1, 2)):
        r, x = need(data, f"r_{name}_pu", f"x_{name}_pu")
        pairs.append(complex(r, x) * base / min(ratings[a], ratings[b]))
    changer, position = tap_changer(data)
    shifts = [0.0, *phase_shifts(data, ["phase_shift_lv_degree", "phase_shift_tv_degree"])]
    for k, (side, z) in enumerate(zip(("hv", "lv", "tv"), star_legs(pairs), strict=True)):
        ratio = rated_kv[k] / nominal[ends[k]]
        if changer and changer.side == side:
            ratio *= changer.factor(position)
        # The star node carries the HV angle, so a lagging LV side has a negative shift here.
        yield pi_branch(f"{row['id']}#{side}", ends[k], star, z, 0.0, ratio, -math.radians(shifts[k]),
                        rated_ka=(_rated_ka(ratings[k], rated_kv[k]), None), element=row["id"], kind="transformers_3w")


def _leg_control(row, data, branches):
    """The changer of a three-winding transformer, seen from its own leg."""
    changer, position = tap_changer(data)
    leg = next(b for b in branches if b.id == f"{row['id']}#{changer.side}")
    return leg.id, replace(changer, side="hv"), position, leg.series_z_pu, leg.tap_ratio / changer.factor(position)


def _load_terms(row, node, base):
    p, q = row["p_mw"] / base, row["q_mvar"] / base
    if row["model"] == "exponential":
        return [(node, p, row["p_exponent"], q, row["q_exponent"])]
    if row["model"] == "zip":
        # Coefficients are ordered Z, I, P.
        return [(node, p * a, e, q * b, e) for a, b, e in zip(row["p_zip"], row["q_zip"], (2.0, 1.0, 0.0), strict=True)]
    exponent = LOAD_EXPONENT[row["model"]]
    return [(node, p, exponent, q, exponent)]


def _tap_band(controller):
    if controller.get("lower_pu") is not None and controller.get("upper_pu") is not None:
        band = controller["lower_pu"], controller["upper_pu"]
    elif controller.get("deadband_pu") is not None:
        half = controller["deadband_pu"] / 2
        band = controller["v_setpoint_pu"] - half, controller["v_setpoint_pu"] + half
    else:
        raise ValueError("Tap controller needs deadband_pu, or lower_pu and upper_pu")
    if band[0] >= band[1]:
        raise ValueError("Tap controller band must have a positive width")
    return band


class _Sources:
    """Voltage control gathered per node, so parallel machines can share a busbar."""

    def __init__(self, size):
        self.controls, self.remote = {}, {}
        self.low, self.high = np.full(size, -np.inf), np.full(size, np.inf)

    def add(self, kind, row, data, node, target, base):
        self.controls.setdefault(target, []).append((kind, row, data, node))
        if target != node:
            self.remote.setdefault(node, set()).add(target)

    def finish(self, vm, va, kinds, base, fail):
        """One control per node. Agreeing setpoints are required; a slack source wins.

        Only the total reactive power of a node is determined by load flow, not its
        split between machines, so the limits of parallel machines are added.
        """
        grid_slack, remote = [False] * len(kinds), []
        for target, sources in self.controls.items():
            first = sources[0][1]
            slacks = [(kind, row) for kind, row, _, _ in sources if row["control"] == "slack"]
            for kind, row, _, _ in sources[1:]:
                if not math.isclose(row["v_setpoint_pu"], first["v_setpoint_pu"], rel_tol=0, abs_tol=1e-9):
                    fail(kind, row, "v_setpoint_pu", f"Voltage setpoint differs from {first['id']} on the same node")
            for kind, row in slacks[1:]:
                if not math.isclose(row.get("va_setpoint_degree", 0), slacks[0][1].get("va_setpoint_degree", 0), rel_tol=0, abs_tol=1e-9):
                    fail(kind, row, "va_setpoint_degree", f"Slack angle differs from {slacks[0][1]['id']} on the same node")
            vm[target] = first["v_setpoint_pu"]
            regulators = {node for *_, node in sources}
            if regulators != {target}:
                kind, row, _, node = next(s for s in sources if s[3] != target)
                if len(regulators) > 1 or slacks:
                    fail(kind, row, "controlled_terminal", "Several nodes regulate this terminal; reactive sharing is not supported")
                    continue
                if any(s[3] == target for others in self.controls.values() for s in others) or len(self.remote[node]) > 1:
                    fail(kind, row, "controlled_terminal", "Remote control conflicts with another voltage control")
                    continue
                remote.append((node, target))
                kinds[node] = "pv"
            else:
                kinds[target] = "slack" if slacks else "pv"
                node = target
            if slacks:
                va[target] = np.deg2rad(slacks[0][1].get("va_setpoint_degree", 0))
                grid_slack[target] = any(kind == "external_grids" for kind, _ in slacks)
            for name, array, open_end in (("q_min_mvar", self.low, -np.inf), ("q_max_mvar", self.high, np.inf)):
                limits = [data.get(name) for _, _, data, _ in sources]
                array[node] = open_end if any(v is None for v in limits) else sum(limits) / base
        return tuple(grid_slack), tuple(remote)


def prepare(network, scenario_id=None, grid_ids=None):
    model, errors = apply_scenario(network, scenario_id)
    if errors:
        return Outcome(diagnostics=errors)
    return compile_model(model, grid_ids)


def compile_model(model, grid_ids=None):
    """prepare() for a model that apply_scenario has already validated.

    Tolerances count as for load flow. A fault study applies with_tolerance itself before it comes here.
    """
    model = with_tolerance(model, 1)
    errors = []
    base = model["base_mva"]

    def fail(kind, row, field, message):
        errors.append(diagnostic("UNSUPPORTED_NETWORK", message, kind, row["id"], field))

    known = {g["id"] for g in model["grids"]}
    grids = set(grid_ids) if grid_ids is not None else known
    if grids - known:
        return Outcome(diagnostics=[diagnostic("UNKNOWN_GRID", "Unknown grid", "grids", i, "id") for i in sorted(grids - known)])
    terminals, active, warnings = _select(model, grids)
    nodes, mapping = _merge_terminals(terminals, active["switches"], fail)
    if not nodes:
        return Outcome(diagnostics=[diagnostic("EMPTY_NETWORK", "No active terminals", "network", model["network_id"], "terminals")])
    nominal = [terminals[i]["nominal_kv"] for i in nodes]
    branches, taps, controllers = [], [], []
    for kind in ("lines", "series_reactors", "transformers_2w", "transformers_3w"):
        for row in active[kind]:
            ends = [mapping[row[side]["terminal"]] for side in CONNECTIONS[kind]]
            field = "impedance"
            try:
                data = resolve(model, kind, row)
                if kind == "lines":
                    branches.append(_line(row, data, *ends, nominal, base))
                elif kind == "series_reactors":
                    if nominal[ends[0]] != nominal[ends[1]]:
                        raise ValueError("Reactor voltage bases differ")
                    rating = row.get("rated_current_ka")
                    branches.append(pi_branch(row["id"], *ends, complex(row["r_ohm"], row["x_ohm"]) * base / nominal[ends[0]] ** 2,
                                              rated_ka=(rating, rating), element=row["id"], kind=kind))
                elif kind == "transformers_2w":
                    branch, changer, position, z, ratio = _transformer_2w(row, data, *ends, nominal, base)
                    branches.append(branch)
                    if (row.get("tap_controller") or {}).get("enabled"):
                        field = "tap_controller"
                        controllers.append((kind, row, row["id"], changer, position, z, ratio))
                else:
                    star = len(nodes)
                    nodes.append(f"{row['id']}#star")
                    nominal.append(data.get("vn_hv_kv") or 1.0)
                    legs = list(_transformer_3w(row, data, ends, star, nominal, base))
                    branches.extend(legs)
                    if (row.get("tap_controller") or {}).get("enabled"):
                        field = "tap_controller"
                        controllers.append((kind, row, *_leg_control(row, data, legs)))
            except (ZeroDivisionError, ValueError) as exc:
                fail(kind, row, field, str(exc))
    size = len(nodes)
    p, q, generation = np.zeros(size), np.zeros(size), np.zeros(size)
    vm, va, kinds = np.ones(size), np.zeros(size), ["pq"] * size
    shunts, terms, sources, banks = [], [], _Sources(size), []
    for kind, row, branch, changer, position, z, ratio in controllers:
        controller = row["tap_controller"]
        try:
            if controller["controlled_terminal"] not in mapping:
                raise ValueError("Controlled terminal is not in service in this study")
            continuous = controller["mode"] == "continuous"
            setpoint = controller["v_setpoint_pu"]
            # A regulator without steps holds its setpoint exactly, so it needs no band.
            band = (setpoint, setpoint) if continuous else _tap_band(controller)
            taps.append(TapControl(row["id"], mapping[controller["controlled_terminal"]], band, changer, position, z, ratio,
                                   setpoint, continuous, branch))
        except ValueError as exc:
            fail(kind, row, "tap_controller", str(exc))
    for kind in ("loads", "asynchronous_machines", "shunts", "synchronous_machines", "static_generators", "external_grids"):
        for row in active[kind]:
            i = mapping[row["bus"]["terminal"]]
            if kind == "loads" and row["model"] != "constant_power":
                terms.extend(_load_terms(row, i, base))
            elif kind in ("loads", "asynchronous_machines"):
                p[i] -= row["p_mw"] / base
                q[i] -= row["q_mvar"] / base
            elif kind == "shunts":
                steps = row.get("steps_max", 1)
                on, y = row.get("steps_on", steps), complex(row["p_mw"], -row["q_mvar"]) / base
                shunts.append((i, on * y))
                controller = row.get("shunt_controller") or {}
                if controller.get("enabled"):
                    if controller["controlled_terminal"] not in mapping:
                        fail(kind, row, "shunt_controller", "Controlled terminal is not in service in this study")
                    else:
                        banks.append(ShuntBank(row["id"], i, mapping[controller["controlled_terminal"]],
                                               (controller["lower_pu"], controller["upper_pu"]), y, on, steps))
            else:
                injected = (row.get("p_mw") or 0) / base
                p[i] += injected
                generation[i] += injected
                if row["control"] == "pq":
                    q[i] += (row.get("q_mvar") or 0) / base
                    continue
                target = row.get("controlled_terminal") or row["bus"]["terminal"]
                if target not in mapping:
                    fail(kind, row, "controlled_terminal", "Controlled terminal is not in service in this study")
                    continue
                sources.add(kind, row, resolve(model, kind, row), i, mapping[target], base)
    grid_slack, remote = sources.finish(vm, va, kinds, base, fail)
    if errors:
        return Outcome(diagnostics=errors + warnings)
    nominal = np.array(nominal, dtype=float)
    arrays = (nominal, p, q, vm, va, sources.low, sources.high, generation)
    for array in arrays:
        array.flags.writeable = False
    snapshot = Snapshot(base, tuple(nodes), mapping, nominal, tuple(branches), tuple(shunts), p, q, vm, va, tuple(kinds),
                        tuple(w.element_ref["element_id"] for w in warnings), tuple(terms), sources.low, sources.high,
                        generation, grid_slack, remote, tuple(taps), tuple(banks))
    return Outcome(value=snapshot, diagnostics=warnings)


def move_tap(snapshot, control, position):
    """Snapshot with one transformer at another position; nothing else changes."""
    k = next(k for k, b in enumerate(snapshot.branches) if b.id == control.branch)
    branches = list(snapshot.branches)
    branches[k] = control.branch_at(branches[k], position)
    taps = tuple(replace(t, position=position) if t.id == control.id else t for t in snapshot.taps)
    return replace(snapshot, branches=tuple(branches), taps=taps)


def switch_bank(snapshot, bank, position):
    """Snapshot with another number of steps of one bank switched on."""
    banks = tuple(replace(b, position=position) if b.id == bank.id else b for b in snapshot.banks)
    return replace(snapshot, shunts=(*snapshot.shunts, (bank.bus, (position - bank.position) * bank.y)), banks=banks)


def build_ybus(snapshot):
    """COO assembly of original pi and off-nominal transformer stamps."""
    rows, cols, values = [], [], []
    for branch in snapshot.branches:
        rows.extend((branch.i, branch.i, branch.j, branch.j))
        cols.extend((branch.i, branch.j, branch.i, branch.j))
        values.extend(branch.stamp)
    for i, value in snapshot.shunts:
        rows.append(i)
        cols.append(i)
        values.append(value)
    size = len(snapshot.node_ids)
    return coo_matrix((values, (rows, cols)), shape=(size, size), dtype=complex).tocsr()
