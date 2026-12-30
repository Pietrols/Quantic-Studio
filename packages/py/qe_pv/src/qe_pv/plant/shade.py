"""Which part of a module loses the light from a given direction?

Two rectangles in parallel planes: the shadow of one on the other is the same rectangle, only moved. So rows shade each other in
closed form. With the sun direction d, the module normal n and the way r from the lower corner of my table to that of the other:

    t = (r . n) / (d . n)              distance to the plane of the other table, along the light
    shadow starts at r - t d           in my own plane, along the row and up the slope

Everything else (walls, trees, tables that look elsewhere) is tested with rays from twelve points of each module.

Two numbers come out of each shadow. `linear` is the shaded part of the area: the light that is missing. `worst` is the shaded part
of the worst cell behind each bypass diode: it limits the current of that whole part, so it decides the electrical loss.

Most modules of a field see the same neighbours. Modules with the same surroundings are calculated once, as one kind.
"""
import math
from dataclasses import dataclass, replace

import numpy as np

ENDLESS = 30.0  # m: what a row does further than this to the left or right of a module makes no difference
LOW_SUN = 4.0  # degrees: a wall is taken into account up to the length of its shadow at this height of the sun
ROWS = 2  # rows in front (and behind, for trackers) that can throw a shadow


@dataclass
class Kinds:
    """`of[m]` is the kind of module m. For each kind one module stands for all."""
    of: np.ndarray
    example: list
    casters: list
    walls: list
    others: list

    def __len__(self):
        return len(self.example)


def _frame(table):
    """(along, back) of a table on the plan."""
    along = table.along
    return along, np.array([along[1], -along[0], 0.0])


def solid(modules, tables, segments):
    """[(rectangle, index of its table)]: what really throws a shadow. Where modules were left out, light comes through.

    Neighbouring columns with the same modules make one rectangle. A tracker turns about the middle of its slope, so there a column
    counts whole as soon as it holds one module.
    """
    held = {}
    for m in modules:
        held.setdefault(m.table, {}).setdefault(round(m.u, 4), []).append((m.v, m.v + m.height, m.u + m.width))
    found = []
    for k, columns in sorted(held.items()):
        table, segment = tables[k], segments[tables[k].segment]
        gap, beside = segment["module_gap_m"] + 1e-3, max(segment["module_gap_m"], segment["frame_gap_m"]) + 1e-3
        open_ = []  # [start, end, (runs up the slope)]
        for u in sorted(columns):
            if table.tracker:
                runs = ((-table.height / 2, table.height / 2),)
            else:
                runs = []
                for v0, v1, _ in sorted(columns[u]):
                    if runs and v0 - runs[-1][1] <= gap:
                        runs[-1] = (runs[-1][0], v1)
                    else:
                        runs.append((v0, v1))
                runs = tuple((round(a, 4), round(b, 4)) for a, b in runs)
            end = max(e for *_, e in columns[u])
            if open_ and open_[-1][2] == runs and u - open_[-1][1] <= beside:
                open_[-1][1] = end
            else:
                open_.append([u, end, runs])
        for start, end, runs in open_:
            for low, high in runs:
                corner = table.corner + start * table.along + (0 if table.tracker else low) * table.up
                found.append((replace(table, corner=corner, length=end - start, height=high - low), k))
    return found


def kinds(modules, tables, segments, keepouts, ground=None):
    """Groups the modules by what stands around them."""
    foot = lambda k: ground(*np.mean(np.asarray(k["polygon"], dtype=float), axis=0)) if ground else 0.0  # noqa: E731
    walls = [(np.asarray(k["polygon"], dtype=float), foot(k) + k["height_m"], foot(k)) for k in keepouts if k["height_m"] > 0]
    if not modules:
        return Kinds(np.zeros(0, dtype=int), [], [], [], [])
    pieces, home = (list(x) for x in zip(*solid(modules, tables, segments), strict=True))
    corner = np.array([t.corner for t in pieces])
    along = np.array([t.along for t in pieces])
    up = np.array([t.up for t in pieces])
    length = np.array([t.length for t in pieces])
    height = np.array([t.height for t in pieces])
    owner = np.array([t.segment for t in pieces])
    turns = np.array([t.tracker for t in pieces])
    base = np.array([tables[k].corner for k in home])  # of the row as it was drawn, so that parts of one row stay together
    middle = corner + along * (length / 2)[:, None] + up * (np.where(turns, 0, height / 2))[:, None]
    half = np.hypot(length, height) / 2
    top = corner[:, 2] + np.where(turns, height / 2, up[:, 2] * height)
    near = []  # per table: parallel tables that can shade it, and tables in other planes
    for k, table in enumerate(tables):
        a, back = _frame(table)
        rel = corner - table.corner
        same = (np.abs(along @ table.along - 1) < 1e-9) & (np.abs(up @ table.up - 1) < 1e-9) & (turns == table.tracker)
        if table.tracker:  # trackers of one area turn together; another area can have another law
            same &= owner == table.segment
        ra, rb, rz, line = rel @ a, rel @ back, rel[:, 2], np.round((base - table.corner) @ back, 3)
        slope = math.atan2(table.up[2], float(table.up @ back))
        off = (np.abs(rb) > 1e-6) | (np.abs(rz) > 1e-6) if table.tracker else -rb * math.sin(slope) + rz * math.cos(slope) > 1e-6
        ahead = np.flatnonzero(same & off)
        chosen = []
        side = np.sign(line[ahead])
        for sign in (-1, 0, 1):  # 0: pieces of the own row that stand higher on uneven ground
            levels = np.unique(line[ahead][side == sign])
            levels = levels[np.argsort(np.abs(levels))][:ROWS]
            chosen += [int(j) for j in ahead if line[j] in levels]
        mine = min(table.corner[2], table.corner[2] - (table.height / 2 if table.tracker else 0))
        reach = np.maximum(0, top - mine) / math.tan(math.radians(LOW_SUN)) + half + math.hypot(table.length, table.height) / 2
        centre = table.corner + table.along * table.length / 2 + (0 if table.tracker else table.height / 2) * table.up
        far = np.hypot(*(middle - centre)[:, :2].T)
        # Tables of the own plane never shade. Tables that look elsewhere may, if they are higher than my lower edge and near enough.
        other = [int(j) for j in np.flatnonzero(~same & (far < reach))]
        other = sorted(other, key=lambda j, far=far: (round(far[j], 3), j))[:12]
        near.append(([(j, float(ra[j]), float(rb[j]), float(rz[j]), float(line[j])) for j in chosen], other))
    of, found, example, casters, seen_walls, seen_others = np.zeros(len(modules), dtype=int), {}, [], [], [], []
    for m, module in enumerate(modules):
        table = tables[module.table]
        parallel, other = near[module.table]
        segment = segments[module.segment]
        rows = {}
        for j, ra, rb, rz, line in parallel:
            start, end = ra - module.u, ra - module.u + length[j]
            if end > -ENDLESS and start < module.width + ENDLESS:
                rows.setdefault((round(rb, 3), round(rz, 3), round(height[j], 3), line), []).append((round(max(start, -ENDLESS), 3), round(min(end, module.width + ENDLESS), 3)))
        shadows = tuple(sorted((key, tuple(sorted(parts))) for key, parts in rows.items()))
        centre = np.array(module.centre)
        touching = tuple(w for w, (polygon, h, _) in enumerate(walls) if _distance(centre[:2], polygon) * math.tan(math.radians(LOW_SUN)) < h - centre[2] + module.height)
        a, back = _frame(table)
        around = tuple(tuple(np.round([(corner[j] - table.corner) @ a - module.u, (corner[j] - table.corner) @ back, corner[j][2] - table.corner[2]], 2)) + (round(length[j], 2), owner[j] if turns[j] else -1, round(float(along[j] @ a), 6), round(float(along[j] @ back), 6), round(float(up[j][2]), 6)) for j in other)
        # The two sides of an east-west row have mirrored surroundings, but the sun reaches them at other hours.
        look = tuple(np.round(table.along[:2], 6))
        key = (module.segment, look, round(module.v, 4), round(table.corner[2], 3) if touching or segment["racking"] != "flush" else 0, shadows, around, tuple(np.round(centre, 2)) if touching else ())
        if key not in found:
            found[key] = len(example)
            example.append(m)
            casters.append(shadows)
            seen_walls.append([walls[w] for w in touching])
            seen_others.append([pieces[j] for j in other])
        of[m] = found[key]
    return Kinds(of, example, casters, seen_walls, seen_others)


def _distance(point, polygon):
    """Distance on the plan from a point to a polygon; zero inside."""
    from .layout import inside

    if inside([point], polygon)[0]:
        return 0.0
    best = math.inf
    for p, q in zip(polygon, np.roll(polygon, -1, axis=0), strict=True):
        way = q - p
        t = min(1.0, max(0.0, float((point - p) @ way) / float(way @ way)))
        best = min(best, float(np.hypot(*(point - p - t * way))))
    return best


def _cover(start, end, low, high, cells):
    """One direction of a rectangle on a row of cells: (covered part of the length, covered part of the worst cell)."""
    size = (high - low) / cells
    a, b = np.clip(start, low, high) - low, np.clip(end, low, high) - low
    long = np.maximum(0.0, b - a)
    first, last = np.ceil(a / size - 1e-9), np.floor(b / size + 1e-9)
    alone = long / size  # the shadow lies within one cell
    ends = np.maximum(first * size - a, b - last * size) / size  # it touches two cells and fills none
    worst = np.where(last > first, 1.0, np.where(last < first, alone, ends))
    return long / (high - low), np.where(long > 0, np.minimum(1.0, worst), 0.0)


def parts(module, orientation, kind):
    """[(diode, low u, high u, cells, low v, high v, cells)] in the plane of the module, from its lower left corner."""
    cells, groups, halves = kind["cells"], kind["cells"]["diodes"], 2 if kind["cells"]["half_cut"] else 1
    across, along = cells["across"] / groups, cells["along"] / halves
    found = []
    for g in range(groups):
        for k in range(halves):
            short, long = (g / groups, (g + 1) / groups, across), (k / halves, (k + 1) / halves, along)
            u, v = (short, long) if orientation == "portrait" else (long, short)
            found.append((g, u[0] * module.width, u[1] * module.width, max(1, round(u[2])), v[0] * module.height, v[1] * module.height, max(1, round(v[2]))))
    return found


def _wall_hits(points, directions, polygon, height, bottom=0.0):
    """[points, directions]: whether the ray meets a vertical prism that stands on the ground."""
    from .layout import inside

    within = inside(points[:, :2], polygon)
    first = np.full((len(points), len(directions)), np.inf)
    first[within] = 0.0
    dx, dy = directions[:, 0], directions[:, 1]
    for p, q in zip(polygon, np.roll(polygon, -1, axis=0), strict=True):
        ex, ey = q - p
        det = dx * ey - dy * ex
        with np.errstate(divide="ignore", invalid="ignore"):
            px, py = p[0] - points[:, 0:1], p[1] - points[:, 1:2]
            s = (px * ey - py * ex) / det
            r = (px * dy - py * dx) / det
        hit = (np.abs(det) > 1e-12) & (s > 1e-9) & (r >= 0) & (r <= 1)
        first = np.where(hit, np.minimum(first, s), first)
    with np.errstate(invalid="ignore"):
        level = points[:, 2:3] + np.where(np.isfinite(first), first, 0) * directions[:, 2]
    # Light from below meets the wall as well, down to the ground. Light from above that arrives below the foot of the wall came through the hill.
    return np.isfinite(first) & (level < height) & ((level > bottom - 1e-9) | (directions[:, 2] > 0))


def _table_hits(points, directions, table):
    """[points, directions]: whether the ray meets a table in another plane. A tracker counts as lying flat."""
    n = np.cross(table.along, table.up)
    low = table.corner - (table.up * table.height / 2 if table.tracker else 0)
    toward = directions @ n
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((low - points) @ n)[:, None] / toward
    reach = points[:, None, :] - low + np.where(np.isfinite(t), t, 0)[..., None] * directions
    u, v = reach @ table.along, reach @ table.up
    return (np.abs(toward) > 1e-9) & (t > 1e-6) & (u >= 0) & (u <= table.length) & (v >= 0) & (v <= table.height)


def shadows(which, modules, tables, segments, types, directions, slopes=None):
    """(linear [kinds, directions], worst [kinds, directions, diodes]).

    `slopes[segment]` is the angle of a tracker for each direction, in radians. Light that comes from behind a module does not count
    here; the caller leaves it out.
    """
    count = max(m["cells"]["diodes"] for m in types.values())
    linear = np.zeros((len(which), len(directions)), dtype=np.float32)
    worst = np.zeros((len(which), len(directions), count), dtype=np.float32)
    for c, m in enumerate(which.example):
        module = modules[m]
        table, segment = tables[module.table], segments[module.segment]
        kind = types[segment["module_id"]]
        a, back = _frame(table)
        da, db, dz = directions @ a, directions @ back, directions[:, 2]
        slope = slopes[module.segment] if table.tracker else math.atan2(table.up[2], float(table.up @ back))
        sine, cosine = np.sin(slope), np.cos(slope)
        front, upward = -db * sine + dz * cosine, db * cosine + dz * sine
        lit = front > 1e-6
        pieces = parts(module, segment["orientation"], kind)
        area = np.zeros((len(pieces), len(directions)))
        cell = np.zeros((len(pieces), len(directions)))
        before = []  # shadows that lie on the module already: (where, left, right, bottom, top), each for all directions
        for (rb, rz, high, _), stretches in which.casters[c]:
            with np.errstate(divide="ignore", invalid="ignore"):
                t = np.where(lit, (-rb * sine + rz * cosine) / np.where(lit, front, 1), -1)
            base = rb * cosine + rz * sine - (high / 2 if table.tracker else 0) - module.v - t * upward
            # Most of the time the shadow of a row falls beside the module. Only the other directions need the exact cover.
            near = np.flatnonzero((t > 1e-9) & (base < module.height) & (base + high > 0))
            if not len(near):
                continue
            aside = (t * da)[near]
            for start, end in stretches:
                # An edge at the end of the reach stands for a row that goes on.
                left = np.full(len(near), -np.inf) if start <= -ENDLESS + 1e-6 else start - aside
                right = np.full(len(near), np.inf) if end >= module.width + ENDLESS - 1e-6 else end - aside
                hit = np.flatnonzero((left < module.width) & (right > 0))
                if not len(hit):
                    continue
                at = near[hit]
                left, right, bottom, top = left[hit], right[hit], base[at], base[at] + high
                own, more = np.zeros((len(pieces), len(at))), np.zeros((len(pieces), len(at)))
                for i, (_, u0, u1, nu, v0, v1, nv) in enumerate(pieces):
                    lu, wu = _cover(left, right, u0, u1, nu)
                    lv, wv = _cover(bottom, top, v0, v1, nv)
                    own[i] = more[i] = lu * lv
                    cell[i, at] = np.maximum(cell[i, at], wu * wv)
                # Shadows of two rows can lie side by side or on top of each other. What lies on an earlier one counts once.
                for where, *edges in before:
                    both = np.flatnonzero(where[at])
                    if not len(both):
                        continue
                    a0, a1, b0, b1 = (e[at[both]] for e in edges)
                    a0, a1, b0, b1 = np.maximum(a0, left[both]), np.minimum(a1, right[both]), np.maximum(b0, bottom[both]), np.minimum(b1, top[both])
                    if not np.any((a1 > a0) & (b1 > b0)):
                        continue
                    for i, (_, u0, u1, _, v0, v1, _) in enumerate(pieces):
                        wide, tall = np.clip(a1, u0, u1) - np.clip(a0, u0, u1), np.clip(b1, v0, v1) - np.clip(b0, v0, v1)
                        more[i, both] -= np.maximum(wide, 0) * np.maximum(tall, 0) / ((u1 - u0) * (v1 - v0))
                area[:, at] = np.minimum(1, np.maximum(np.maximum(area[:, at], own), area[:, at] + more))
                full = [np.zeros(len(directions), dtype=bool), *(np.zeros(len(directions)) for _ in range(4))]
                for whole, part in zip(full, (True, left, right, bottom, top), strict=True):
                    whole[at] = part
                before.append(full)
        # No cell can be shaded less than the mean of all cells, also when several shadows meet on it.
        cell = np.maximum(cell, area)
        if which.walls[c] or which.others[c]:
            corner = table.corner + module.u * table.along + module.v * table.up
            grid = [(u0 + (u1 - u0) * x, v0 + (v1 - v0) * y) for _, u0, u1, _, v0, v1, _ in pieces for x, y in _SPOTS[len(pieces) > 3]]
            spots = np.array([corner + u * table.along + v * table.up for u, v in grid])
            hit = np.zeros((len(spots), len(directions)), dtype=bool)
            for polygon, high, bottom in which.walls[c]:
                hit |= _wall_hits(spots, directions, polygon, high, bottom)
            for other in which.others[c]:
                hit |= _table_hits(spots, directions, other)
            hit = hit.reshape(len(pieces), -1, len(directions))
            area = np.maximum(area, hit.mean(axis=1))
            cell = np.maximum(cell, hit.any(axis=1))
        weight = np.array([(u1 - u0) * (v1 - v0) for _, u0, u1, _, v0, v1, _ in pieces])
        linear[c] = np.where(lit, weight @ area / weight.sum(), 0)
        for g in range(kind["cells"]["diodes"]):
            # The two halves of a half-cut module work side by side: each gives half of the current.
            worst[c, :, g] = np.where(lit, np.mean([cell[i] for i, piece in enumerate(pieces) if piece[0] == g], axis=0), 0)
    return linear, worst


_SPOTS = {False: ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)), True: ((0.5, 0.25), (0.5, 0.75))}


def hemisphere(step=5):
    """Directions of the whole sphere and their solid angles: [D, 3], [D]. Heights and bearings at the middle of each patch."""
    height = np.radians(np.arange(-90 + step / 2, 90, step))
    bearing = np.radians(np.arange(step, 360, 2 * step))
    h, b = (g.ravel() for g in np.meshgrid(height, bearing, indexing="ij"))
    directions = np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1)
    solid = (np.sin(h + math.radians(step / 2)) - np.sin(h - math.radians(step / 2))) * math.radians(2 * step)
    return directions, solid


def horizon_line(profile, bearing_deg):
    """Height of the horizon in degrees for each bearing."""
    if not profile:
        return np.zeros_like(np.asarray(bearing_deg, dtype=float))
    points = np.array(sorted((float(a) % 360, float(h)) for a, h in profile))
    return np.interp(bearing_deg, points[:, 0], points[:, 1], period=360)


def sky(which, modules, tables, segments, types, horizon, angle=None):
    """(part of the sky light, part of the ground light) that each kind still sees, 1 for a module that stands alone.

    An even sky and an even ground. `angle` is the angle of all trackers in radians.
    """
    directions, solid = hemisphere()
    slopes = {k: np.full(len(directions), angle or 0.0) for k, s in enumerate(segments) if s["racking"] == "tracker"}
    hidden, _ = shadows(which, modules, tables, segments, types, directions, slopes)
    bearing = np.degrees(np.arctan2(directions[:, 0], directions[:, 1])) % 360
    height = np.degrees(np.arcsin(directions[:, 2]))
    above, clear = height > 0, height > horizon_line(horizon, bearing)
    light, ground, far = [], [], []
    for c, m in enumerate(which.example):
        table = tables[modules[m].table]
        _, back = _frame(table)
        slope = (angle or 0.0) if table.tracker else math.atan2(table.up[2], float(table.up @ back))
        normal = -back * math.sin(slope) + np.array([0, 0, math.cos(slope)])
        weight = np.maximum(0, directions @ normal) * solid
        light.append(np.sum(weight * (1 - hidden[c]) * clear * above) / np.sum(weight * clear * above))
        far.append(np.sum(weight * clear * above) / np.sum(weight * above))
        below = np.sum(weight * ~above)
        ground.append(np.sum(weight * (1 - hidden[c]) * ~above) / below if below > 1e-9 else 1.0)
    return np.array(light), np.array(ground), np.array(far)
