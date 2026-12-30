"""One year of a plant, hour by hour, and where the energy goes.

    light       sun height -> light on the plane -> horizon -> shadows -> glass -> dust
    modules     module curve at that light and temperature -> strings with their bypass diodes -> inputs of the inverter
    plant       spread of the modules, cables, inverter with its limits, transformer, own use, outages of the plant, limit of the grid

Every arrow is a line of the ledger, in the order above. A loss is counted against what arrived at its line, so the percentages
multiply and do not add.
"""
from collections import Counter
from datetime import timedelta

import numpy as np

from qe_pv.adapters.pvlib import models

from .electrical import (
    Curves,
    depths,
    energy_points,
    peak,
    side_by_side,
    spread_loss,
)
from .inverter import Converter
from .layout import build, ground_of
from .shade import horizon_line, kinds, shadows, sky
from .wiring import connect, k_side, resistance

TRACKER_ANGLES = np.radians(np.arange(-60, 61, 20))


class Plant:
    """What the drawing fixes, before any weather: modules, strings, shadows by direction are asked from here."""

    def __init__(self, design, wire=True):
        self.design = design
        self.types = {m["id"]: m for m in design["modules"]}
        self.modules, self.tables = build(design, models.darkest_day)
        self.ground = ground_of(design)
        self.segments = design["segments"]
        self.diodes, self.misfit = {}, {}
        for name, module in self.types.items():
            if module.get("diode"):
                self.diodes[name], self.misfit[name] = module["diode"], None
            else:
                self.diodes[name], self.misfit[name] = models.fit_diode(module)
        self.faces, self.face_of = self._faces()
        self.removed = []
        self._leave_shaded()
        self.kinds = kinds(self.modules, self.tables, self.segments, design["keepouts"], self.ground)
        self.volts = [self._volts(z) for z in design["zones"]]
        self.strings, self.inverters, self.combiners, self.idle = [], [], [], []
        if wire:
            self.wire()

    def wire(self):
        self.strings, self.inverters, self.combiners, self.idle = connect(self.design, self.modules, self.volts, [self._light(k) for k in range(len(self.segments))])

    def _light(self, number):
        """What decides the light of an area beside its direction. A string is calculated with one light, so it stays among areas that agree here."""
        s = self.segments[number]
        table = next((t for t in self.tables if t.segment == number), None)
        if table is None:
            return ()
        row = (round(table.height, 2), round(_pitch(self, number), 2))
        turn = (s["tracker"]["largest_angle_deg"], s["tracker"]["backtrack"], *(row if s["tracker"]["backtrack"] else ())) if s["racking"] == "tracker" else ()
        back = (*row, s["base_height_m"]) if self.types[s["module_id"]]["bifaciality_percent"] and s["racking"] in ("fixed", "tracker") else ()
        return (*turn, -1, *back, -1, s.get("extra_dust_percent", 0))

    def _faces(self):
        """All directions in which modules look: (segment, side)."""
        faces, of = {}, []
        for m in self.modules:
            key = (m.segment, k_side(m) if self.segments[m.segment]["racking"] == "east_west" else "")
            of.append(faces.setdefault(key, len(faces)))
        return list(faces), np.array(of, dtype=int)

    def _volts(self, zone):
        segment = next(s for s in self.segments if s["id"] == zone["segment_ids"][0])
        model, limits = self.diodes[segment["module_id"]], self.design["site"]["design_temperatures"]
        cold, hot = limits["cold_cell_c"], limits["hot_cell_c"]
        # In the cold the full light gives the highest voltage; in the heat it decides whether the input still tracks.
        return (float(models.open_circuit(model, 1000.0, cold)), float(models.best_point(model, 1000.0, hot)[1]), float(models.best_point(model, 1000.0, cold)[1]))

    def _leave_shaded(self):
        """Takes out modules that a wall or tree shades within the hours that the user wants to keep clear."""
        for k in self.design["keepouts"]:
            clear = k.get("clear")
            if not clear or not k["height_m"]:
                continue
            height, bearing = models.darkest_day(self.design["site"]["latitude_deg"], clear["from_h"], clear["to_h"])
            up = height > 0
            h, b = np.radians(height[up]), np.radians(bearing[up])
            to_sun = np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1)
            found = kinds(self.modules, self.tables, self.segments, [k], self.ground)
            blank = kinds(self.modules, self.tables, self.segments, [])
            slopes = {i: np.zeros(len(to_sun)) for i, s in enumerate(self.segments) if s["racking"] == "tracker"}
            with_wall = shadows(found, self.modules, self.tables, self.segments, self.types, to_sun, slopes)[0].sum(axis=1)
            without = shadows(blank, self.modules, self.tables, self.segments, self.types, to_sun, slopes)[0].sum(axis=1)
            keep = [m for m in range(len(self.modules)) if with_wall[found.of[m]] <= without[blank.of[m]] + 1e-3]
            stay = set(keep)
            self.removed += [module.key for m, module in enumerate(self.modules) if m not in stay]
            self.modules = [self.modules[m] for m in keep]
            self.faces, self.face_of = self._faces()

    @property
    def wired(self):
        return [m for s in self.strings for m in s.modules]

    def rated_kw(self):
        return sum(self.types[self.segments[self.modules[m].segment]["module_id"]]["p_mpp_w"] for m in self.wired) / 1000


class Ledger:
    """Losses in their order. Each line holds one value for each hour."""

    def __init__(self):
        self.lines = []

    def add(self, name, label, before, after, group):
        self.lines.append((name, label, group, np.asarray(before, dtype=float) - np.asarray(after, dtype=float), np.asarray(before, dtype=float)))
        return after


def simulate(plant, weather, progress=lambda *_: None):
    """`weather`: start (UTC datetimes), hours (length of each interval), ghi, dhi or None, air_c, wind_ms, all as arrays."""
    conditions, site = plant.design["conditions"], plant.design["site"]
    start, hours = weather["start"], np.asarray(weather["hours"], dtype=float)
    middle = [s + timedelta(hours=float(h) / 2) for s, h in zip(start, hours, strict=True)]
    month = np.array([m.astimezone(weather["zone"]).month - 1 for m in middle])
    where = models.sun(middle, site)
    ghi = np.asarray(weather["ghi"], dtype=float)
    dhi = np.minimum(np.asarray(weather["dhi"], dtype=float), ghi) if weather["dhi"] is not None else models.split_global(ghi, where["zenith"], middle)
    lift = np.sin(np.radians(np.maximum(where["height"], 0)))
    # Very near the horizon the measured difference GHI - DHI divided by almost nothing gives nonsense.
    dni = np.where(where["height"] > 2, (ghi - dhi) / np.maximum(lift, 1e-6), 0.0)
    space = models.outside(middle)
    dni = np.minimum(dni, space)
    dhi = np.where(where["height"] > 2, ghi - dni * lift, ghi)
    day = np.flatnonzero((where["height"] > 0) & (ghi > 0))
    progress(0.1, "sun and sky")
    K = len(day)
    view = {k: v[day] for k, v in where.items()}
    light = {"ghi": ghi[day], "dhi": dhi[day], "dni": dni[day], "outside": space[day]}
    air, wind = np.asarray(weather["air_c"], dtype=float)[day], np.asarray(weather["wind_ms"], dtype=float)[day]
    albedo = np.asarray(site["albedo"])[month[day]]
    site_dust = 1 - np.asarray(conditions["soiling_percent"], dtype=float)[month[day]] / 100
    h, b = np.radians(view["height"]), np.radians(view["bearing"])
    to_sun = np.stack([np.cos(h) * np.sin(b), np.cos(h) * np.cos(b), np.sin(h)], axis=1)
    behind = view["height"] < horizon_line(site["horizon"], view["bearing"])

    # Where each face looks, and how trackers turn.
    slopes, looks = {}, []
    for number, side in plant.faces:
        s = plant.segments[number]
        if s["racking"] == "tracker":
            table = next(t for t in plant.tables if t.segment == number)
            law = s["tracker"]
            theta = models.tracker_angle(view, s["azimuth_deg"] - 90, law["largest_angle_deg"], table.height / _pitch(plant, number), law["backtrack"])
            slopes[number] = np.radians(theta)
            looks.append((np.abs(theta), np.where(theta >= 0, s["azimuth_deg"], s["azimuth_deg"] + 180) % 360))
        else:
            looks.append((np.full(K, float(s["tilt_deg"])), np.full(K, (s["azimuth_deg"] + (180 if side == "b" else 0)) % 360)))
    dark, worst = shadows(plant.kinds, plant.modules, plant.tables, plant.segments, plant.types, to_sun, slopes)
    progress(0.35, "shadows")
    seen_sky, seen_ground, far = _views(plant, slopes, K)
    progress(0.45, "view of the sky")

    count = np.zeros(len(plant.kinds))
    for m in plant.wired:
        count[plant.kinds.of[m]] += 1
    kind_face = np.array([plant.face_of[m] for m in plant.kinds.example])
    faces = []
    for f, (tilt, azimuth) in enumerate(looks):
        number, _ = plant.faces[f]
        segment = plant.segments[number]
        module = plant.types[segment["module_id"]]
        dust = site_dust * (1 - segment.get("extra_dust_percent", 0) / 100)
        plane = models.plane_light(tilt, azimuth, view, light, albedo, conditions["sky_model"])
        glass, glass_sky, glass_ground = models.glass(conditions["glass"], plane["aoi"], tilt)
        mine = np.flatnonzero((kind_face == f) & (count > 0))
        weight = count[mine]
        n = weight.sum()
        if n == 0:
            faces.append(None)
            continue
        beam = plane["direct"] + plane["ring"]
        clear = np.where(behind, 0.0, beam)
        shaded = weight @ dark[mine] / n
        sky_part, ground_part, far_part = (weight @ x[mine] / n for x in (seen_sky, seen_ground, far))
        after_far = clear + plane["sky"] * far_part + plane["ground"]
        after_near = clear * (1 - shaded) + plane["sky"] * far_part * sky_part + plane["ground"] * ground_part
        after_glass = clear * (1 - shaded) * glass + plane["sky"] * far_part * sky_part * glass_sky + plane["ground"] * ground_part * glass_ground
        direct = clear * glass * dust
        rest_of = lambda s, g, dust=dust, far_part=far_part, plane=plane, glass_sky=glass_sky, glass_ground=glass_ground: (plane["sky"] * far_part * s * glass_sky + plane["ground"] * g * glass_ground) * dust  # noqa: E731
        rear = np.zeros(K)
        if module["bifaciality_percent"] and conditions["rear"] and segment["racking"] in ("fixed", "tracker"):
            table = next(t for t in plant.tables if t.segment == number)
            pitch = _pitch(plant, number)
            height = segment["base_height_m"] + (0 if segment["racking"] == "tracker" else table.height / 2 * np.sin(np.radians(segment["tilt_deg"])))
            back = models.rear_light(tilt, azimuth, view, light, albedo, table.height / pitch, height, pitch)
            rear = back * module["bifaciality_percent"] / 100 * (1 - conditions["rear"]["structure_shade_percent"] / 100) * (1 - conditions["rear"]["mismatch_percent"] / 100)
        faces.append({"n": n, "area": n * module["length_m"] * module["width_m"], "watt": n * module["p_mpp_w"], "module": module, "model": plant.diodes[module["id"]], "plane": beam + plane["sky"] + plane["ground"], "far": after_far, "near": after_near, "glass": after_glass,
                      "dust": after_glass * dust, "rear": rear, "direct": direct, "rest": rest_of(sky_part, ground_part) + rear, "rest_of": rest_of, "direct_only": plane["direct"], "glass_factor": np.broadcast_to(glass, (K,)), "dust_factor": dust, "parts": {"beam": beam, "clear": clear, "sky": plane["sky"], "ground": plane["ground"]}, "tilt": tilt, "azimuth": azimuth, "aoi": plane["aoi"], "shaded": shaded})
    for f in faces:
        if f:
            _heat(f, air, wind, conditions["heat"])
            if conditions["heat"].get("capacity_kj_per_m2k"):
                _slow(f, weather, day, conditions["heat"])
            f["curves"] = Curves(f["model"], f["module"]["cells"]["diodes"], f["direct"], f["rest"], f["cell"])
            f["single"] = _single(f)
    progress(0.6, "module curves")

    answer = _electrical(plant, faces, dark, worst, seen_sky, seen_ground, day, light, weather, hours, month, air, wind, where, ghi, count, progress)
    return answer | {"far": far, "seen_ground": seen_ground, "albedo": albedo}


def _pitch(plant, number):
    """Distance from row to row as built. One row alone stands far from all others."""
    levels = {}
    for t in plant.tables:
        if t.segment == number:
            levels.setdefault(t.row, t)
    rows = sorted(levels)
    if len(rows) < 2:
        return 100.0
    first, second = levels[rows[0]], levels[rows[1]]
    back = np.array([first.along[1], -first.along[0]])
    return float(abs((second.corner[:2] - first.corner[:2]) @ back)) / (rows[1] - rows[0])


def _views(plant, slopes, count):
    """Part of the sky and of the ground that each kind sees: [kinds, hours]. It changes with the hour only for trackers."""
    horizon = plant.design["site"]["horizon"]

    def ask(angle):
        return sky(plant.kinds, plant.modules, plant.tables, plant.segments, plant.types, horizon, angle)

    if not slopes:
        return [np.broadcast_to(x[:, None], (len(x), count)) for x in ask(None)]  # the same in every hour, stored once
    at = [ask(float(a)) for a in TRACKER_ANGLES]
    out = []
    for part in range(3):
        table = np.array([x[part] for x in at])  # [angles, kinds]
        rows = np.zeros((table.shape[1], count))
        for c, m in enumerate(plant.kinds.example):
            angle = slopes.get(plant.modules[m].segment)
            rows[c] = table[0, c] if angle is None else np.interp(angle, TRACKER_ANGLES, table[:, c])
        out.append(rows)
    return out


def _heat(face, air, wind, heat):
    """Cell temperature from the balance of heat: light in, electricity and heat out."""
    module = face["module"]
    full = face["dust"] + face["rear"]
    yield_ = np.full_like(full, 0.2)
    area = module["length_m"] * module["width_m"]
    for _ in range(4):
        cell = air + heat["absorption"] * full * (1 - yield_) / (heat["u_constant"] + heat["u_wind"] * wind)
        power = models.best_point(face["model"], full, cell)[0]
        yield_ = np.divide(power, full * area, out=np.zeros_like(full), where=full > 1)
    face["cell"] = cell


def _slow(face, weather, day, heat):
    """The module stores heat, so its temperature follows the light late. Each interval holds one light; its mean temperature counts.

        C dT/dt = U (T_end - T)      ->      T = T_end + (T_start - T_end) exp(-t U / C)
    """
    air, wind = np.asarray(weather["air_c"], dtype=float), np.asarray(weather["wind_ms"], dtype=float)
    end = air.copy()
    end[day] = face["cell"]
    u = heat["u_constant"] + heat["u_wind"] * wind
    x = np.asarray(weather["hours"], dtype=float) * 3600 * u / (heat["capacity_kj_per_m2k"] * 1000)
    now, mean = end[0], np.zeros(len(end))
    fade = np.exp(-x)
    for k in range(len(end)):
        mean[k] = end[k] + (now - end[k]) * (1 - fade[k]) / x[k]
        now = end[k] + (now - end[k]) * fade[k]
    face["steady"], face["late"], face["cell"] = face["cell"], x[day], mean[day]


def _single(face):
    """Best power of one evenly lit module for any light of the hour, at 25 degC and at its temperature, read from a table."""
    parts = np.array([0.01, 0.03, 0.06, 0.1, 0.16, 0.24, 0.34, 0.46, 0.6, 0.76, 0.92, 1.08])
    full = np.maximum(face["direct"] + face["rest"], 1e-3)
    level = parts[:, None] * full
    cool = models.best_point(face["model"], level, 25.0)[0] / level
    warm = models.best_point(face["model"], level, np.broadcast_to(face["cell"], level.shape))[0] / level

    def read(table, light):
        x = np.clip(light / full, parts[0], parts[-1])
        k = np.clip(np.searchsorted(parts, x) - 1, 0, len(parts) - 2)
        hours = np.arange(len(full))
        w = (x - parts[k]) / (parts[k + 1] - parts[k])
        return light * (table[k, hours] * (1 - w) + table[k + 1, hours] * w)

    return lambda light: (read(cool, light), read(warm, light))


def _electrical(plant, faces, dark, worst, seen_sky, seen_ground, day, light, weather, hours, month, air, wind, where, ghi, count, progress):
    design, conditions = plant.design, plant.design["conditions"]
    K, T = len(day), len(hours)
    of, spread = plant.kinds.of, {}
    # Strings with the same kinds of modules behave alike; so do inputs with the same strings.
    makeup, members = {}, []
    for s in plant.strings:
        key = (int(plant.face_of[s.modules[0]]), tuple(sorted(Counter(int(of[m]) for m in s.modules).items())))
        members.append(makeup.setdefault(key, len(makeup)))
    looks = []
    for face, parts in makeup:
        f = faces[face]
        which, n = np.array([k for k, _ in parts]), np.array([c for _, c in parts], dtype=float)
        size = n.sum()
        rest = f["rest_of"](n @ seen_sky[which] / size, n @ seen_ground[which] / size) + f["rear"]
        bright = f["direct"] * (1 - n @ dark[which] / size) + rest
        open_, full = f["single"](f["direct"] + rest)[1], f["single"](f["direct"] + f["rest"])[1]
        cool, warm = f["single"](bright)
        groups = f["module"]["cells"]["diodes"]
        shade = worst[which][:, :, :groups]  # [kinds, hours, groups]
        touched = shade.max(axis=(0, 2)) > 1e-3
        looks.append({"face": face, "size": int(size), "light": bright, "cool": cool * size, "warm": warm * size, "touched": touched,
                      "levels": depths(np.moveaxis(shade, 0, 1).reshape(K, -1), np.repeat(n, groups)), "open": np.divide(open_, full, out=np.ones(K), where=full > 0)})
    apart = [bool(z.get("optimizer")) for z in design["zones"]]
    alone = {}  # best power of one module of each kind, for zones where every module works for itself
    for s, member in zip(plant.strings, members, strict=True):
        if apart[s.zone]:
            face, parts_ = list(makeup)[member]
            for c, _ in parts_:
                if c not in alone:
                    alone[c] = _module_alone(faces[face], dark[c], worst[c], seen_sky[c], seen_ground[c])
    inputs, input_of = {}, {}
    for number, inverter in enumerate(plant.inverters):
        for k in range(next(i for i in design["inverters"] if i["id"] == inverter.kind)["mppt_count"]):
            own = [j for j in inverter.strings if plant.strings[j].input == k]
            if own:
                key = (inverter.kind, tuple(sorted(Counter(members[j] for j in own).items())), apart[inverter.zone])
                input_of[number, k] = inputs.setdefault(key, len(inputs))
    solved = []
    for done, (kind, parts, single) in enumerate(inputs):
        solved.append(_input(next(i for i in design["inverters"] if i["id"] == kind), parts, looks, faces, K, [dict(k[1]) for k in makeup], alone if single else None))
        progress(0.6 + 0.25 * (done + 1) / len(inputs), "strings and inputs")

    total = {k: np.zeros(K) for k in ("nominal", "cool", "warm", "best", "window")}
    for s in members:
        look = looks[s]
        total["nominal"] += look["light"] * faces[look["face"]]["module"]["p_mpp_w"] * look["size"] / 1e6
        total["cool"] += look["cool"] / 1000
        total["warm"] += look["warm"] / 1000
    optimized = any(apart)
    sums_of = ("optimizer", "quality", "early")
    share = {"quality": 1 - conditions["module_quality_loss_percent"] / 100, "early": 1 - conditions["first_light_loss_percent"] / 100}
    sums, feeds, energy_at = {k: np.zeros(K) for k in sums_of}, [], {}
    for number, inverter in enumerate(plant.inverters):
        zone, own_feeds = design["zones"][inverter.zone], []
        for k in range(next(i for i in design["inverters"] if i["id"] == inverter.kind)["mppt_count"]):
            if (number, k) not in input_of:
                continue
            answer = solved[input_of[number, k]]
            total["best"] += answer["best"] / 1000
            total["window"] += answer["power"] / 1000
            power = answer["power"] / 1000
            unit = zone.get("optimizer")
            for name, part in ({"optimizer": unit["efficiency_percent"] / 100 if unit else 1.0} | share).items():
                power = power * part
                sums[name] += power
            own = [j for j in inverter.strings if plant.strings[j].input == k]
            first = plant.strings[own[0]]
            look = looks[members[own[0]]]
            key = (look["face"], len(first.modules), len(own), bool(unit))
            if key not in energy_at:
                # The loss depends on light and heat, so it is worked out where this face really makes its energy.
                energy_at[key] = energy_points(look["light"], faces[key[0]]["cell"], look["warm"], hours[day])
            # Resistance that the whole current of the input would meet: each string carries its share, each combiner cable the share of its strings.
            ohm = sum(resistance(zone["string_cable"], plant.strings[j].cable_m) for j in own) / len(own) ** 2
            ohm += sum((len(box.strings) / len(own)) ** 2 * resistance(zone["main_cable"], box.cable_m) for box in plant.combiners if box.inverter == number and plant.strings[box.strings[0]].input == k)
            own_feeds.append({"power": power, "volts": np.maximum(answer["volts"], 1.0), "ohm": ohm, "kind": key, "input": k})
        feeds.append(own_feeds)
    progress(0.9, "inverters and grid")

    def spread_in(key, number):
        """Loss by differences between modules in a year of operation. A module with its own optimiser holds nobody back."""
        if key[3]:
            return 0.0
        sigma = conditions.get("yearly_spread_percent", 0) / 100 * (number - 1)
        if (key, sigma) not in spread:
            spread[key, sigma] = spread_loss(faces[key[0]]["model"], key[1], key[2], conditions["spread"], conditions["spread"]["seed"], energy_at[key], sigma)
        return spread[key, sigma]

    ledger = Ledger()
    detail = {"fed": [], "cable_loss": []}
    arrive, volts_of, old = _aged(feeds, conditions, conditions["year"], spread_in, K, detail)
    wide = lambda x: _whole(x, day, T)  # noqa: E731
    area = sum(f["area"] for f in faces if f)
    mean = lambda name: sum(f[name] * f["area"] for f in faces if f) / area  # noqa: E731
    steps = [("plane", "Tilt of the modules"), ("far", "Horizon"), ("near", "Shadows on the light"), ("glass", "Reflection at the glass"), ("dust", "Dust")]
    level = ghi.astype(float)
    for name, label in steps:
        level = ledger.add(name, label, level, wide(mean(name)), "light")
    if any(np.any(f["rear"]) for f in faces if f):
        level = ledger.add("rear", "Light on the back", level, wide(mean("dust") + mean("rear")), "light")
    power = wide(total["nominal"])
    nominal = power
    for name, label, value in (("weak", "Weak light", total["cool"]), ("heat", "Temperature", total["warm"]), ("electrical_shade", "Shadows on the strings", total["best"]),
                               ("window", "Voltage or current limit of the input", total["window"]), *([("optimizer", "Conversion in the optimisers", sums["optimizer"])] if optimized else []), ("quality", "Module quality", sums["quality"]), ("early", "First hours of light", sums["early"]), ("age", "Age", old["age"]),
                               ("spread", "Differences between modules", old["spread"]), ("wires", "Cables on the direct-current side", old["wires"])):
        power = ledger.add(name, label, power, wide(value), "dc")
    made, power, per_inverter, _ = _to_meter(plant, weather, arrive, volts_of, wide, power, ledger)
    before_limit = power
    limit = grid_limit(conditions["delivery"])
    if limit is not None:
        power = ledger.add("grid_limit", "Limit of the grid", power, np.minimum(power, limit), "ac")

    def year(number):
        """(power at the meter, input that the inverters turned away, output they have left), kW for each interval, in any year of operation."""
        dc, volts, _ = _aged(feeds, conditions, number, spread_in, K)
        note = Ledger()
        _, out, _, rest = _to_meter(plant, weather, dc, volts, wide, wide(sum(dc)), note)
        turned = next(x[3] for x in note.lines if x[0] == "clipping")
        return (out, turned, rest) if limit is None else (np.minimum(out, limit), turned, np.minimum(rest, np.maximum(0.0, limit - np.maximum(out, 0.0))))

    return {"ledger": ledger, "hours": hours, "month": month, "nominal": nominal, "grid": power, "meter": before_limit, "year": year, "inverter_volts": [wide(v) for v in volts_of], "feeds": feeds, **detail, "made": made, "dc": wide(sum(arrive) if arrive else np.zeros(K)), "plane": wide(mean("plane")), "cell": _whole(_mean_cell(faces), day, T, np.nan),
            "height": where["height"], "sun": {k: v[day] for k, v in where.items()}, "spread": spread, "faces": faces, "aoi": [f["aoi"] if f else None for f in faces], "day": day, "looks": looks, "members": members, "dark": dark, "per_inverter": per_inverter, "seen_sky": seen_sky, "area": area, "light": light}


def grid_limit(delivery):
    """kW, or None. An apparent power counts with the power factor of the plant."""
    found = [delivery["grid_limit_kw"], delivery["grid_limit_kva"] * delivery.get("power_factor", 1) if delivery.get("grid_limit_kva") is not None else None]
    return min((x for x in found if x is not None), default=None)


def _aged(feeds, conditions, year, spread_in, count, detail=None):
    """`detail` collects the power before the cables and their loss for each input. Direct current at each inverter after age, differences between modules and cables: ([kW], [V], {line: kW of all})."""
    sums = {k: np.zeros(count) for k in ("age", "spread", "wires")}
    age = (1 - conditions["yearly_loss_percent"] / 100) ** (year - 1)
    arrive, volts_of = [], []
    for own in feeds:
        dc, weighted = np.zeros(count), np.zeros(count)
        if detail is not None:
            detail["fed"].append([])
            detail["cable_loss"].append([])
        for f in own:
            power = f["power"] * age
            sums["age"] += power
            power = power * (1 - spread_in(f["kind"], year))
            sums["spread"] += power
            loss = np.minimum(power, (power * 1000 / f["volts"]) ** 2 * f["ohm"] / 1000)
            if detail is not None:
                detail["fed"][-1].append(power)
                detail["cable_loss"][-1].append(loss)
            power = power - loss
            sums["wires"] += power
            dc += power
            weighted += power * f["volts"]
        arrive.append(dc)
        volts_of.append(np.divide(weighted, dc, out=np.zeros(count), where=dc > 0))
    return arrive, volts_of, sums


def _to_meter(plant, weather, arrive, volts_of, wide, power, ledger):
    """From the inverter inputs to the meter: (output of all inverters, power at the meter, [(output, input, turned away)], output that the inverters have left)."""
    design, delivery = plant.design, plant.design["conditions"]["delivery"]
    factor = delivery.get("power_factor", 1)
    machines = {i["id"]: Converter(i, factor) for i in design["inverters"]}
    air = np.asarray(weather["air_c"], dtype=float)
    ac, below, over, sleep, lost, left = (np.zeros(len(air)) for _ in range(6))
    per_inverter = []
    for inverter, dc, volts in zip(plant.inverters, arrive, volts_of, strict=True):
        machine = machines[inverter.kind]
        out, used, small, clipped = machine.convert(wide(dc), wide(volts), air)
        ac, below, over = ac + out, below + small, over + clipped
        left += np.maximum(0.0, machine.rating(air) - out)
        sleep += np.where(out > 0, 0.0, machine.kind["night_w"] / 1000)
        amps, cores = output_current(machine.kind, out, factor)
        lost += cores * amps ** 2 * resistance(design["zones"][inverter.zone]["ac_cable"], inverter.cable_m) / 1000
        per_inverter.append((out, used, clipped))
    power = ledger.add("start", "Below the start of the inverter", power, power - below, "ac")
    power = ledger.add("clipping", "Power limit of the inverter", power, power - over, "ac")
    power = ledger.add("conversion", "Conversion in the inverter", power, ac, "ac")
    made = power
    power = ledger.add("ac_wires", "Cables on the alternating-current side", power, power - np.minimum(lost, power), "ac")
    if delivery["transformer"]:
        t = delivery["transformer"]
        iron = np.where((power > 0) | (not t["off_at_night"]), t["iron_kw"], 0.0)
        power = ledger.add("transformer", "Transformer", power, power - iron - t["copper_kw"] * (power / factor / t["rated_kva"]) ** 2, "ac")
    power = ledger.add("own_use", "Own use", power, power - sleep - np.where(made > 0, delivery["own_use_kw"], delivery["own_use_night_kw"]), "ac")
    power = ledger.add("outage", "Plant not available", power, power - np.maximum(power, 0) * delivery["unavailable_percent"] / 100, "ac")
    return made, power, per_inverter, left * (1 - delivery["unavailable_percent"] / 100)


def output_current(kind, kw, factor=1.0):
    """(current in A, number of conductors that carry it) at the output of an inverter, or of a converter for a direct-current network."""
    if kind.get("output") == "dc":
        return kw * 1000 / kind["v_ac_v"], 2
    return kw * 1000 / (3 ** 0.5 * kind["v_ac_v"] * factor), 3


def _whole(values, day, length, empty=0.0):
    out = np.full(length, empty, dtype=float)
    out[day] = values
    return out


def _mean_cell(faces):
    own = [f for f in faces if f]
    return sum(f["cell"] * f["n"] for f in own) / sum(f["n"] for f in own)


def _module_alone(face, dark, worst, sky_part, ground_part):
    """Best power in W of one module of a kind, with its own shadow, its own sky light and its own bypass diodes."""
    groups = face["module"]["cells"]["diodes"]
    rest = face["rest_of"](sky_part, ground_part) + face["rear"]
    power = face["single"](face["direct"] * (1 - dark) + rest)[1]
    touched = worst[:, :groups].max(axis=1) > 1e-3
    if np.any(touched):
        open_, full = face["single"](face["direct"] + rest)[1], face["single"](face["direct"] + face["rest"])[1]
        curves = face["curves"]
        volts = np.einsum("hl,hlc->hc", depths(worst[touched][:, :groups], np.ones(groups)), curves.volts[touched])
        scale = np.divide(open_, full, out=np.ones(len(full)), where=full > 0)[touched]
        power = power.copy()
        power[touched] = peak(curves.current[touched] * scale[:, None], volts)[0]
    return power


def _input(kind, parts, looks, faces, count, makeup=None, alone=None):
    """Best power of one input without its limits, its power within them, and its voltage: arrays over the hours, in W and V."""
    low, high, most = kind["v_mpp_min_v"], kind["v_mpp_max_v"], kind.get("i_dc_max_a") or np.inf
    if alone is not None:
        total, high_v = np.zeros(count), np.zeros(count)
        for s, n in parts:
            total += n * sum(m * alone[c] for c, m in makeup[s].items())
            face = faces[looks[s]["face"]]
            high_v = np.maximum(high_v, looks[s]["size"] * models.best_point(face["model"], np.maximum(face["direct"] + face["rest"], 1e-3), face["cell"])[1])
        # The optimisers bring the string to a voltage that the input can use.
        volts = np.clip(high_v, low, high)
        power = np.where(total / np.maximum(volts, 1) > most, volts * most, total)
        return {"best": total, "power": power, "volts": volts}
    alike = {looks[s]["face"] for s, _ in parts}
    curves, amount = [], []
    for s, n in parts:
        look = looks[s]
        c = faces[look["face"]]["curves"]
        volts = c.string(look["levels"])
        # The curves hold the mean sky light of the face. A string at the edge of the field sees more sky, one in the middle less.
        curves.append((c.current * look["open"][:, None], volts))
        amount.append(n)
    best, power, volts = np.zeros(count), np.zeros(count), np.zeros(count)
    simple = np.ones(count, dtype=bool)
    if len(alike) > 1 or len({looks[s]["size"] for s, _ in parts}) > 1:
        simple[:] = False
    elif len(parts) > 1:
        for s, _ in parts:
            simple &= ~looks[s]["touched"]
    if np.any(simple):  # strings that work alike: add their powers
        for (current, v), n in zip(curves, amount, strict=True):
            a, _ = peak(current[simple], v[simple])
            b, u = peak(current[simple], v[simple], low, high)
            best[simple] += n * a
            power[simple] += n * b
            volts[simple] = np.maximum(volts[simple], u)
    mixed = ~simple
    if np.any(mixed):
        grid, total = side_by_side([(i[mixed], v[mixed]) for i, v in curves], amount)
        best[mixed] = peak(total, grid)[0]
        power[mixed], volts[mixed] = peak(total, grid, low, high)
    amps = np.divide(power, volts, out=np.zeros(count), where=volts > 0)
    power = np.where(amps > most, volts * most, power)
    return {"best": np.maximum(best, power), "power": power, "volts": volts}
