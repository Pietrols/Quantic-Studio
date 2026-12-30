"""PowerFactory networks from a DGS text file (.dgs) to network v1 (WP-3.45).

Field names come from DIgSILENT's DGS interface documentation (007, 2014). Units, signs and tap direction were checked against
two open programs that read the same fields, pandapower (BSD licence) and PowSyBl (MPL 2.0), and against solved cases.

    terminal <- cubicle -> element        a cubicle joins side obj_bus of an element to the terminal that holds it
    an open switch in a cubicle           the element ends at a terminal of its own, behind an open switch
    element and type                      stay apart, as in PowerFactory
"""
import cmath
import math

from qe_core.power.network import windings

from qe_power.io.build import Builder, ImportProblem

from .tables import read_tables

USAGE = {0: "busbar", 1: "junction", 2: "internal"}
SWITCH = {"cbk": "circuit_breaker", "dct": "disconnector", "sdc": "load_break", "swt": "load_break"}
HUGE = 1e5  # PowerFactory writes 999999 for a value that is not given
SILENT = {"ElmNet", "ElmSubstat", "ElmTrfstat", "ElmSite", "ElmZone", "ElmArea", "ElmFeeder", "ElmBoundary", "ElmBranch", "ElmOwner", "ElmGrpowner"}
KNOWN = {"ElmTerm", "ElmCoup", "ElmLne", "ElmTr2", "ElmTr3", "ElmLod", "ElmLodmv", "ElmXnet", "ElmSym", "ElmAsm", "ElmGenstat", "ElmShnt", "ElmSind", "ElmZpu"}
CARRIES = "What it carries is missing"


def read_dgs(text, name, frequency_hz=50):
    world = read_tables(text)
    if not world["ElmTerm"]:
        raise ImportProblem("the file has no terminals (ElmTerm)")
    stated = {n.number("frnom", 0) for n in world["ElmNet"]} - {0}
    if len(stated) > 1 or stated - {50, 60}:
        raise ImportProblem("the grids of the file need one frequency of 50 or 60 Hz")
    build = Builder(name, 100, int(stated.pop()) if stated else frequency_hz)
    if not build.model["grids"][0]["frequency_hz"] or not any(n.has("frnom") for n in world["ElmNet"]):
        build.note("ASSUMED", f"The file gives no frequency; {frequency_hz} Hz is used")
    _Reader(world, build).run()
    return build.finish()


def oblique(steps, percent, degree):
    """Complex ratio of a tap changer that turns the voltage. Without an extra voltage the angle itself is the step."""
    if not percent:
        return cmath.exp(1j * math.radians(steps * degree))
    return 1 + steps * percent / 100 * cmath.exp(1j * math.radians(degree))


class _Reader:
    def __init__(self, world, build):
        self.world, self.build = world, build
        self.hertz = build.model["grids"][0]["frequency_hz"]
        self.ends, self.types, self.slack = {}, {}, False
        self.dead = set()

    def run(self):
        self.terminals()
        self.cubicles()
        for kind, read in (("ElmCoup", self.coupler), ("ElmLne", self.line), ("ElmTr2", self.transformer), ("ElmTr3", self.three_winding), ("ElmSind", self.reactor), ("ElmZpu", self.common),
                           ("ElmLod", self.load), ("ElmLodmv", self.load), ("ElmShnt", self.shunt), ("ElmXnet", self.grid), ("ElmSym", self.machine), ("ElmGenstat", self.converter), ("ElmAsm", self.motor)):
            for thing in self.world[kind]:
                read(thing)
        for kind, things in self.world.tables.items():
            if kind.startswith("Elm") and kind not in KNOWN | SILENT:
                for thing in things:
                    self.lost(thing, f"Objects of class {kind}. {CARRIES}")
        if not self.slack:
            self.reference()
        self.builder_ids()

    def note(self, code, text, thing):
        self.build.note(code, text, thing.name)

    def lost(self, thing, why):
        self.note("NOT_IMPORTED", why, thing)

    def off(self, thing):
        return thing.whole("outserv") == 1

    # Places

    def terminals(self):
        for t in self.world["ElmTerm"]:
            if t.whole("systype") == 1 or (t.has("phtech") and t.whole("phtech") not in (0, 1)):
                self.dead.add(t.key)
                self.lost(t, "Terminals of direct current, or without all three phases, and all that hangs on them")
                continue
            solved = t.has("m:u")
            self.build.terminal(t.key, t.name, t.number("uknom"), t.number("m:u"), t.number("m:phiu"), 0, 0, self.off(t))
            row = self.build.model["terminals"][-1]
            row["usage"] = USAGE.get(t.whole("iUsage"), "junction")
            if not solved:
                for field in ("initial_vm_pu", "initial_va_degree"):
                    row.pop(field, None)
                self.build.solution.pop(row["id"], None)

    def cubicles(self):
        open_at = {}
        for s in self.world["StaSwitch"]:
            cubicle = s.ref("fold_id")
            if cubicle is not None and s.whole("on_off", 1) == 0:
                open_at[cubicle.key] = s
        if self.world["StaSwitch"]:
            self.build.note("SIMPLIFIED", "Closed switches inside cubicles are not drawn. An open one becomes a switch of its own")
        for c in self.world["StaCubic"]:
            place, thing = c.ref("fold_id"), c.ref("obj_id")
            if place is None or thing is None or place.kind != "ElmTerm":
                continue
            self.ends.setdefault(thing.key, {})[c.whole("obj_bus")] = (place.key, open_at.get(c.key))

    def places(self, thing, count):
        """Bus numbers of all sides, or None when the element hangs in the air or on something that is not imported."""
        found = self.ends.get(thing.key, {})
        if any(k not in found for k in range(count)):
            self.lost(thing, "Elements that are not connected on every side")
            return None
        if any(found[k][0] in self.dead for k in range(count)):
            return None  # named with its terminal
        numbers = []
        for k in range(count):
            number, gap = found[k]
            if gap is not None and count > 1 and not self.off(thing):
                number = self.stub(number, thing, k)
            numbers.append(number)
        return numbers

    def cut(self, thing):
        """An element with one side does nothing when its switch is open."""
        return self.off(thing) or any(gap is not None for _, gap in self.ends.get(thing.key, {}).values())

    def stub(self, number, thing, side):
        """The open end of a line or transformer: energised from the other side, and separated here by an open switch."""
        key = f"{number}-open-{thing.key}-{side}"
        self.build.terminal(key, f"{thing.name}, open end", self.build.kv[number], 0, 0, 0, 0, False)
        self.build.model["terminals"][-1]["usage"] = "internal"
        self.build.add("switches", f"{thing.name}-open-{side}", **{"from": self.build.at(number, thing.name), "to": self.build.at(key, thing.name)}, kind="circuit_breaker", closed=False)
        return key

    def at(self, number, thing):
        return self.build.at(number, thing.name)

    def type_row(self, group, source, fields, variant=""):
        """The project type for a type object of the file, made once for every variant."""
        key = source.key + variant
        if key not in self.types:
            row = {"id": self.build.fresh(source.name), "name": source.name, **{k: v for k, v in fields.items() if v is not None}}
            self.build.model["types"].setdefault(group, []).append(row)
            self.types[key] = row["id"]
        return self.types[key]

    def builder_ids(self):
        """Terminals carry the name of the file as ID where it is unique, because people know their busbars by name."""
        model, names = self.build.model, {}
        for row in model["terminals"]:
            names.setdefault(row["name"], []).append(row["id"])
        new = {ids[0]: name for name, ids in names.items() if len(ids) == 1 and (name not in self.build.used or name == ids[0])}
        for rows in model.values():
            for row in rows if isinstance(rows, list) else ():
                for side in ("from", "to", "hv", "lv", "tv", "bus"):
                    if side in row:
                        row[side] = {"terminal": new.get(row[side]["terminal"], row[side]["terminal"])}
                control = row.get("tap_controller")
                if control:
                    control["controlled_terminal"] = new.get(control["controlled_terminal"], control["controlled_terminal"])
        for row in model["terminals"]:
            row["id"] = new.get(row["id"], row["id"])
        self.build.solution = {new.get(k, k): v for k, v in self.build.solution.items()}

    # Branches

    def coupler(self, c):
        numbers = self.places(c, 2)
        if numbers is None:
            return
        usage = c.text("aUsage")
        self.build.add("switches", c.name, off=self.off(c), **{"from": self.at(numbers[0], c), "to": self.at(numbers[1], c)}, kind=SWITCH.get(usage, "coupler"), closed=c.whole("on_off", 1) == 1)

    def line(self, line):
        source, numbers = line.ref("typ_id"), self.places(line, 2)
        if numbers is None:
            return
        if source is None or source.kind != "TypLne":
            self.lost(line, "Lines without a line type of their own: built from sections, towers or a cable system. The connection is missing")
            return
        r, x = source.number("rline"), source.number("xline")
        if r == 0 == x:
            self.build.add("switches", line.name, off=self.off(line), **{"from": self.at(numbers[0], line), "to": self.at(numbers[1], line)}, kind="coupler", closed=True)
            self.note("SIMPLIFIED", "A line without impedance became a closed switch", line)
            return
        given = lambda field: source.number(field) if source.has(field) and abs(source.number(field)) < HUGE else None  # noqa: E731
        omega = 2 * math.pi * self.hertz

        def charging(b, c):
            return source.number(b) if source.has(b) else round(omega * source.number(c), 9) if source.has(c) else None

        cable = source.text("aohl_").lower() == "cab" or (source.has("cohl_") and source.whole("cohl_") == 0)
        r0, x0 = given("rline0"), given("xline0")
        rating = (source.number("InomAir") if line.whole("inAir") == 1 and source.number("InomAir") > 0 else source.number("sline")) * line.number("fline", 1)
        zero = {"r0_ohm_per_km": r0, "x0_ohm_per_km": x0, "b0_us_per_km": charging("bline0", "cline0")} if x0 else {}
        fields = {"r_ohm_per_km": r, "x_ohm_per_km": x, "b_us_per_km": charging("bline", "cline"), "max_current_ka": source.number("sline") if source.number("sline") > 0 else None,
                  "end_temperature_celsius": source.number("rtemp") if source.number("rtemp") > 20 else None, **zero}
        kind = "cable" if cable else "line"
        more = {}
        if rating > 0 and not math.isclose(rating, source.number("sline")):
            more["overrides"] = {"max_current_ka": rating}
        length = line.number("dline")
        if length <= 0:
            self.lost(line, "Lines without a length. The connection is missing")
            return
        self.build.add("lines", line.name, off=self.off(line), **{"from": self.at(numbers[0], line), "to": self.at(numbers[1], line)}, model="type", type_kind=kind, type_id=self.type_row(kind, source, fields),
                       length_km=length, parallel=max(1, line.whole("nlnum", 1)), **more)

    def reactor(self, s):
        numbers = self.places(s, 2)
        if numbers is None:
            return
        if not s.has("xrea"):
            self.lost(s, "Series reactors without an impedance in ohm. The connection is missing")
            return
        self.build.add("series_reactors", s.name, off=self.off(s), **{"from": self.at(numbers[0], s), "to": self.at(numbers[1], s)}, r_ohm=s.number("rrea"), x_ohm=s.number("xrea"))

    def common(self, z):
        """Common impedance: per unit on its own rating, between any two voltages."""
        numbers = self.places(z, 2)
        if numbers is None:
            return
        size, there = z.number("Sn"), complex(z.number("r_pu"), z.number("x_pu"))
        back = complex(z.number("r_pu_ji", there.real), z.number("x_pu_ji", there.imag))
        if size <= 0 or there == 0:
            self.lost(z, "Common impedances without a rating or an impedance. The connection is missing")
            return
        if abs(there - back) > 1e-9 * abs(there):
            self.note("SIMPLIFIED", "A common impedance that differs by direction has the mean of both", z)
        self.build.branch(z.name, numbers[0], numbers[1], (there + back) / 2 * self.build.base / size, 0, 1, 0, 0, self.off(z))
        for k, end in enumerate(("i", "j")):
            self.build.shunt(f"{z.name}-{end}", numbers[k], z.number(f"g{end}_pu") * size, z.number(f"b{end}_pu") * size, self.off(z))

    def magnetising(self, t, size, percent, kilowatt, ends, count=1):
        """No-load current as shunts at the terminals `ends` (bus number, rated kV), in equal parts. Y = S0 / U^2, iron losses as real part."""
        whole, losses = percent / 100 * size, kilowatt / 1000
        if whole <= 0 and losses <= 0:
            return
        magnetic = math.sqrt(max(0.0, whole ** 2 - losses ** 2))
        for number, kv in ends:
            scale = count / len(ends) * (self.build.kv[number] / kv) ** 2
            self.build.shunt(f"{t.name}-no-load", number, losses * scale, -magnetic * scale, self.off(t))
        self.note("SIMPLIFIED", "The no-load current and iron losses became shunts at the terminals. They stay when only the transformer is switched off", t)

    def measured(self, t):
        if t.whole("mTaps:SIZEROW") > 1 and t.whole("iMeasTap", 1) == 1:
            self.lost(t, "Measured data for each tap position. The data of the type are used for all positions")

    def neutral(self, thing, side, letter, group):
        """Star point: brought out and earthed directly, through an impedance, or not at all."""
        connection = dict(zip(("h", "m", "l") if len(group) == 3 else ("h", "l"), group, strict=True))[letter]
        field = f"cgnd_{letter}"
        if not connection.endswith("N") or not thing.has(field):
            return {}
        if thing.whole(field) != 0:
            return {f"neutral_{side}": {"earthing": "isolated"}}
        r, x = thing.number(f"re0tr{'3' if len(group) == 3 else ''}_{letter}"), thing.number(f"xe0tr{'3' if len(group) == 3 else ''}_{letter}")
        return {f"neutral_{side}": {"earthing": "impedance", "r_ohm": r, "x_ohm": x} if r or x else {"earthing": "solid"}}

    def group_of(self, source, sides, clocks):
        letters = [source.text(f"{'tr3cn' if len(sides) == 3 else 'tr2cn'}_{s}").upper() for s in sides]
        turns = [source.number(c) for c in clocks]
        if not all(letters) or any(t != int(t) for t in turns):
            return None, letters
        text = letters[0] + "".join(letter.lower() + str(int(t) % 12) for letter, t in zip(letters[1:], turns, strict=True))
        try:
            return text, windings(text)
        except ValueError:
            return None, letters

    def transformer(self, t):
        source, numbers = t.ref("typ_id"), self.places(t, 2)
        if numbers is None:
            return
        if source is None or source.kind != "TypTr2":
            self.lost(t, "Transformers without a type. The connection is missing")
            return
        if t.whole("i_auto") == 1:
            self.note("SIMPLIFIED", "Autotransformers are treated as transformers with two separate windings, which matters for faults to earth only", t)
        self.measured(t)
        group, letters = self.group_of(source, ("h", "l"), ("nt2ag",))
        zero = {"uk0_percent": source.number("uk0tr"), "ur0_percent": source.number("ur0tr")} if source.number("uk0tr") > 0 else {}
        fields = {"sn_mva": source.number("strn"), "vn_hv_kv": source.number("utrn_h"), "vn_lv_kv": source.number("utrn_l"), "uk_percent": source.number("uktr"), "pcu_kw": source.number("pcutr"), **zero}
        step, neutral, position, low, high = source.number("dutap"), source.whole("nntap0"), t.whole("nntap"), source.whole("ntpmn"), source.whole("ntpmx")
        phase, more, ratio = source.number("phitr") % 360, {}, 1 + 0j
        turns = position != neutral and not (source.has("itapch") and source.whole("itapch") == 0)
        if source.has("itapch") and source.whole("itapch") == 0:
            step = 0
        if phase == 180 and step:
            step, phase = -step, 0
        if step and phase == 0 and low < high:
            fields |= {"tap_step_percent": step, "tap_neutral": neutral, "tap_min": low, "tap_max": high, "tap_side": "hv" if source.whole("tap_side") == 0 else "lv"}
            more["tap_position"] = min(max(position, low), high)
            if more["tap_position"] != position:
                self.note("SIMPLIFIED", "The tap position lies outside the range of its type and was moved to the end", t)
            if t.whole("ntrcn") == 1 and t.text("imldc", "V") in ("V", "0"):
                more["tap_controller"] = self.regulator(t, numbers)
            elif t.whole("ntrcn") == 1:
                self.note("SIMPLIFIED", "A tap changer that controls power, or the voltage behind a line, keeps the position of the file", t)
        elif turns and phase:
            ratio = oblique(position - neutral, step, source.number("phitr"))
            if source.whole("tap_side") == 1:
                ratio = 1 / ratio
            self.note("SIMPLIFIED", "A phase-shifting tap changer keeps the position of the file and cannot be moved here. Its winding connection is not kept, so faults to earth need it again", t)
        shift = 30 * source.number("nt2ag") + math.degrees(cmath.phase(ratio))
        key = ""
        if group and ratio == 1:
            fields["vector_group"] = group
            more |= self.neutral(t, "hv", "h", letters) | self.neutral(t, "lv", "l", letters)
        else:  # without a readable vector group, or with turned phases, only the turn itself is kept
            fields |= {"phase_shift_degree": shift} | ({"tap_ratio": abs(ratio)} if abs(ratio) != 1 else {})
            key = f"/{shift:.6f}/{abs(ratio):.6f}"
        count = max(1, t.whole("ntnum", 1))
        # Between the two halves of the leakage impedance in the file, which is the same as half at each end.
        self.magnetising(t, source.number("strn"), source.number("curmg"), source.number("pfe"), [(numbers[0], source.number("utrn_h")), (numbers[1], source.number("utrn_l"))], count)
        if count > 1:
            self.note("SIMPLIFIED", "Parallel transformers in one object became one object each", t)
        for k in range(count):
            self.build.add("transformers_2w", t.name if count == 1 else f"{t.name}-{k + 1}", off=self.off(t), hv=self.at(numbers[0], t), lv=self.at(numbers[1], t), model="type",
                           type_id=self.type_row("transformer_2w", source, fields, key), **more)

    def regulator(self, t, numbers):
        side = t.whole("t2ldc", 1)
        if t.has("p_rem"):
            self.note("SIMPLIFIED", "A tap changer that watches a distant place watches its own terminal here", t)
        setpoint, low, high = t.number("usetp", 1), t.number("usp_low"), t.number("usp_up")
        if not 0 < low < high and t.whole("i_cont") != 1:
            step = abs(t.ref("typ_id").number("dutap")) / 100
            low, high = setpoint - step, setpoint + step
            self.note("ASSUMED", "No voltage band for a tap changer in the file; one tap step above and below the setpoint is used", t)
        control = {"enabled": True, "controlled_terminal": self.at(numbers[min(side, 1)], t)["terminal"], "v_setpoint_pu": setpoint, "mode": "continuous" if t.whole("i_cont") == 1 else "stepped"}
        return control | ({"lower_pu": low, "upper_pu": high} if 0 < low < high else {})

    def three_winding(self, t):
        source, numbers = t.ref("typ_id"), self.places(t, 3)
        if numbers is None:
            return
        if source is None or source.kind != "TypTr3":
            self.lost(t, "Transformers without a type. The connection is missing")
            return
        self.measured(t)
        size = {s: source.number(f"strn3_{s}") for s in "hml"}
        volts = {s: source.number(f"utrn3_{s}") for s in "hml"}
        fields = {f"sn_{ours}_mva": size[s] for ours, s in (("hv", "h"), ("lv", "m"), ("tv", "l"))}
        # The impedance voltages belong to the pairs HV-MV, MV-LV and LV-HV, each on the smaller rating.
        for pair, field, a, b in (("hl", "h", "h", "m"), ("lt", "m", "m", "l"), ("ht", "l", "l", "h")):
            small = min(size[a], size[b])
            z, r = source.number(f"uktr3_{field}") / 100, source.number(f"pcut3_{field}") / 1000 / small if small else 0
            if r > z or small <= 0:
                raise ImportProblem(f"line {source.line}: type {source.name} has copper losses above its impedance voltage, or no rating")
            fields |= {f"r_{pair}_pu": r, f"x_{pair}_pu": math.sqrt(z * z - r * r)}
        base = source.number("nt3ag_h")
        group, letters, turned = None, [], dict.fromkeys("hml", 0.0)
        for s in "hml":
            angle = source.number(f"ph3tr_{s}") % 360
            if angle not in (0, 180) or (angle and not source.number(f"du3tp_{s}")):
                moved_by = oblique(t.whole(f"n3tap_{s}") - source.whole(f"n3tp0_{s}"), source.number(f"du3tp_{s}"), source.number(f"ph3tr_{s}"))
                turned[s] = math.degrees(cmath.phase(moved_by))
                volts[s] *= abs(moved_by)
                if moved_by != 1:
                    self.note("SIMPLIFIED", "A phase-shifting tap changer keeps the position of the file and cannot be moved here. Its winding connection is not kept, so faults to earth need it again", t)
        if base == 0 and not any(turned.values()):
            group, letters = self.group_of(source, "hml", ("nt3ag_m", "nt3ag_l"))
        fields |= {"vector_group": group} if group else {
            "phase_shift_lv_degree": 30 * (source.number("nt3ag_m") - base) + turned["h"] - turned["m"], "phase_shift_tv_degree": 30 * (source.number("nt3ag_l") - base) + turned["h"] - turned["l"]}
        more, moved = {}, dict(volts)
        for ours, s in (("hv", "h"), ("lv", "m"), ("tv", "l")):
            step, neutral, position = source.number(f"du3tp_{s}"), source.whole(f"n3tp0_{s}"), t.whole(f"n3tap_{s}")
            angle = source.number(f"ph3tr_{s}") % 360
            if angle == 180:
                step = -step
            elif angle:
                continue  # already in the rated voltage and the shift
            low, high = source.whole(f"n3tmn_{s}"), source.whole(f"n3tmx_{s}")
            if not step:
                continue
            if "tap_step_percent" not in fields and low < high and low <= position <= high:
                fields |= {"tap_step_percent": step, "tap_neutral": neutral, "tap_min": low, "tap_max": high, "tap_side": ours}
                more["tap_position"] = position
            elif position != neutral:
                moved[s] = volts[s] * (1 + (position - neutral) * step / 100)
                self.note("SIMPLIFIED", "Only one winding can have a tap changer here. The other one keeps the position of the file in its rated voltage", t)
        rated = {f"vn_{ours}_kv": volts[s] for ours, s in (("hv", "h"), ("lv", "m"), ("tv", "l"))}
        changed = {f"vn_{ours}_kv": moved[s] for ours, s in (("hv", "h"), ("lv", "m"), ("tv", "l")) if moved[s] != volts[s]}
        if changed:
            more["overrides"] = changed
        if t.whole("ntrcn") == 1 and "tap_position" in more:
            self.note("SIMPLIFIED", "The automatic tap changer of a three-winding transformer keeps the position of the file", t)
        if group:
            for ours, s in (("hv", "h"), ("lv", "m"), ("tv", "l")):
                more |= self.neutral(t, ours, s, letters)
        count, key = max(1, t.whole("nt3nm", 1)), "".join(f"/{turned[s]:.6f}/{volts[s]:.6f}" for s in "hml") if any(turned.values()) else ""
        place = source.whole("i3loc") if source.whole("i3loc") in (0, 1, 2) else 0
        self.magnetising(t, size["h"], source.number("curm3"), source.number("pfe"), [(numbers[place], volts["hml"[place]])], count)
        for k in range(count):
            self.build.add("transformers_3w", t.name if k == 0 else f"{t.name}-{k + 1}", off=self.off(t), hv=self.at(numbers[0], t), lv=self.at(numbers[1], t), tv=self.at(numbers[2], t), model="type",
                           type_id=self.type_row("transformer_3w", source, fields | rated, key), **more)

    # One side

    def power(self, thing, p, q, s, cos):
        """P and Q from whatever two values the input mode of the object names."""
        mode = thing.text("mode_inp", "PQ").upper()
        sign = -1 if thing.whole("pf_recap") == 1 else 1
        active, reactive, apparent, factor = thing.number(p), thing.number(q), thing.number(s), thing.number(cos, 1)
        tangent = sign * math.sqrt(max(0.0, 1 - factor ** 2)) / factor if factor else 0
        if mode in ("SC", "CS"):
            return apparent * factor, apparent * factor * tangent
        if mode in ("PC", "CP"):
            return active, active * tangent
        if mode in ("QC", "CQ") and (tangent or not reactive):
            if not reactive:
                return 0.0, 0.0
            return reactive / tangent, reactive
        if mode in ("SP", "PS"):
            return active, sign * math.sqrt(max(0.0, apparent ** 2 - active ** 2))
        if mode in ("SQ", "QS"):
            return math.sqrt(max(0.0, apparent ** 2 - reactive ** 2)), reactive
        if mode not in ("PQ", "QP", "DEF"):
            self.note("ASSUMED", f"Input mode {mode} does not fit the data; active and reactive power of the file are used", thing)
        return active, reactive

    def load(self, load):
        numbers = self.places(load, 1)
        if numbers is None:
            return
        p, q = self.power(load, "plini", "qlini", "slini", "coslini")
        scale, off, source = load.number("scale0", 1), self.cut(load), load.ref("typ_id")
        p, q = p * scale, q * scale
        shares = self.dependency(load, source)
        if shares is None or p < 0:
            if p < 0 and shares:
                self.note("SIMPLIFIED", "A load with negative power became a fixed power, whatever the voltage", load)
            self.build.load(load.name, numbers[0], "constant_power", p, q, off)
        elif p or q:
            self.build.add("loads", load.name, off=off, bus=self.at(numbers[0], load), p_mw=p, q_mvar=q, **shares)

    def dependency(self, load, source):
        """How the load follows the voltage: None is constant power.

        P = P0 (a u^e0 + b u^e1 + (1 - a - b) u^e). Exponents 0, 1 and 2 are the ZIP model; one term alone is the exponential one.
        """
        if source is None:
            self.note("ASSUMED", "Loads without a load type have constant power", load)
            return None
        terms = {}
        for ours, letter, exponent in (("p", "P", "kpu"), ("q", "Q", "kqu")):
            a, b = source.number(f"a{letter}"), source.number(f"b{letter}")
            last = source.number(exponent, 0 if not source.has(f"a{letter}") else 2)
            weights = {}
            for share, power in ((a, source.number(exponent + "0", 0)), (b, source.number(exponent + "1", 1)), (1 - a - b, last)):
                if abs(share) > 1e-9:
                    weights[power] = weights.get(power, 0) + share
            terms[ours] = weights
        if all(set(w) == {0} for w in terms.values()):
            return None
        if all(len(w) == 1 for w in terms.values()) and not all(set(w) <= {0, 1, 2} for w in terms.values()):
            return {"model": "exponential", **{f"{k}_exponent": next(iter(w)) for k, w in terms.items()}}
        if all(set(w) <= {0, 1, 2} and all(v >= 0 for v in w.values()) for w in terms.values()):
            return {"model": "zip", **{f"{k}_zip": [w.get(2, 0.0), w.get(1, 0.0), w.get(0, 0.0)] for k, w in terms.items()}}
        self.note("SIMPLIFIED", "Voltage dependence with several exponents, or with negative shares, has no counterpart here. The load has constant power", load)
        return None

    def shunt(self, s):
        numbers = self.places(s, 1)
        if numbers is None:
            return
        kind, rated, kv = s.whole("shtype"), s.number("ushnm"), self.build.kv[numbers[0]]
        r, x = s.number("rrea"), s.number("xrea")
        if kind == 1 and (r or x):
            y = 1 / complex(r, x)
        elif kind == 1 and rated > 0 and s.has("qrean"):
            y = complex(0, -s.number("qrean") / rated ** 2)
        elif kind == 2 and s.has("bcap"):
            y = complex(s.number("gparac"), s.number("bcap")) * 1e-6
        elif kind == 2 and rated > 0 and s.has("qcapn"):
            y = complex(0, s.number("qcapn") / rated ** 2)
        elif kind in (0, 1, 2) and rated > 0 and s.has("qtotn"):
            y = complex(0, (-1 if kind == 1 else 1) * s.number("qtotn") / rated ** 2)
            if kind == 0:
                self.note("SIMPLIFIED", "Filters keep their reactive power at rated frequency only. For a harmonic study they must be entered again", s)
        else:
            self.lost(s, "Shunts of other kinds, or without a rating")
            return
        most, on = max(1, s.whole("ncapx", 1)), s.whole("ncapa", 1)
        more = {"steps_max": most, "steps_on": min(on, most)} if most > 1 or on != 1 else {}
        self.build.shunt(s.name, numbers[0], y.real * kv ** 2, y.imag * kv ** 2, self.cut(s), **more)
        if s.whole("iswitch") == 1:
            self.note("SIMPLIFIED", "A shunt with automatic switching keeps the steps of the file", s)

    def grid(self, g):
        numbers = self.places(g, 1)
        if numbers is None:
            return
        off, control = self.cut(g), {"SL": "slack", "PV": "pv", "PQ": "pq"}.get(g.text("bustp", "SL").upper(), "slack")
        if control == "slack" and not off:
            self.slack = True
        fields = {"p_mw": g.number("pgini"), "q_mvar": g.number("qgini")} if control != "slack" else {"va_setpoint_degree": g.number("phiini")}
        if control != "pq":
            fields["v_setpoint_pu"] = g.number("usetp", 1)
        for ours, theirs in (("s_sc_max_mva", "snss"), ("s_sc_min_mva", "snssmin"), ("rx_max", "rntxn"), ("rx_min", "rntxnmin"), ("x0x1_max", "x0tx1"), ("x0x1_min", "x0tx1min"), ("r0x0_max", "r0tx0"), ("r0x0_min", "r0tx0min"),
                             ("x2x1_max", "z2tz1"), ("x2x1_min", "z2tz1min")):
            if g.has(theirs) and (g.number(theirs) > 0 or theirs.startswith("r")):
                fields[ours] = g.number(theirs)
        self.build.add("external_grids", g.name, off=off, bus=self.at(numbers[0], g), control=control, **fields)

    def held(self, thing):
        """Whether a machine holds its voltage. Two generations of the field exist."""
        return thing.whole("iv_mode") == 1 if thing.has("iv_mode") else thing.text("av_mode", "constq").lower() == "constv"

    def machine(self, m):
        numbers, source = self.places(m, 1), m.ref("typ_id")
        if numbers is None:
            return
        count, off, motor = max(1, m.whole("ngnum", 1)), self.cut(m), m.whole("i_mot") == 1
        p, q = (v * count * (-1 if motor else 1) for v in self.power(m, "pgini", "qgini", "sgini", "cosgini"))
        if motor and (p or q):
            self.note("ASSUMED", "The power of a motor is taken as consumption, in MW and Mvar", m)
        control = "slack" if m.whole("ip_ctrl") == 1 or m.text("bustp") == "SL" else "voltage" if self.held(m) else "pq"
        self.slack |= control == "slack" and not off
        fields, type_id = {"p_mw": p}, {}
        if control == "pq":
            fields["q_mvar"] = q
        else:
            fields["v_setpoint_pu"] = m.number("usetp", 1)
            if control == "slack":
                fields["va_setpoint_degree"] = m.number("phiini")
        rating = source.number("sgn") * count if source is not None else 0
        for ours, theirs in (("q_min_mvar", "q_min"), ("q_max_mvar", "q_max")):
            place = source if source is not None and m.whole("iqtype") != 0 and source.has(theirs) else m
            if place.has(theirs) and rating and abs(place.number(theirs)) < 9998:
                fields[ours] = place.number(theirs) * rating
        if fields.get("q_min_mvar", 0) == 0 == fields.get("q_max_mvar", 0):
            for field in ("q_min_mvar", "q_max_mvar"):
                fields.pop(field, None)
        for ours, theirs in (("p_min_mw", "Pmin_uc"), ("p_max_mw", "Pmax_uc")):
            if m.has(theirs) and abs(m.number(theirs)) < 9998:
                fields[ours] = m.number(theirs) * count
        if source is not None:
            u = source.number("ugn")
            plate = {"sn_mva": source.number("sgn"), "vn_kv": u, "cos_phi": source.number("cosn"), "xdss_pu": source.number("xdss"), "x2_pu": source.number("x2sy"), "x0_pu": source.number("x0sy")}
            plate = {k: v for k, v in plate.items() if v > 0}
            if source.has("rstr") and rating and u:
                plate["rdss_ohm"] = source.number("rstr") * u ** 2 / source.number("sgn")
            type_id = {"type_id": self.type_row("synchronous_machine", source, plate)}
            if count > 1:
                fields["overrides"] = {"sn_mva": rating, **({"rdss_ohm": plate["rdss_ohm"] / count} if "rdss_ohm" in plate else {})}
        self.build.add("synchronous_machines", m.name, off=off, bus=self.at(numbers[0], m), control=control, **fields, **type_id)

    def converter(self, g):
        numbers = self.places(g, 1)
        if numbers is None:
            return
        count = max(1, g.whole("ngnum", 1))
        p, q = (v * count for v in self.power(g, "pgini", "qgini", "sgini", "cosgini"))
        control = {"control": "voltage", "v_setpoint_pu": g.number("usetp", 1)} if self.held(g) else {"control": "pq"}
        size = {"sn_mva": g.number("sgn") * count} if g.number("sgn") > 0 else {}
        self.build.add("static_generators", g.name, off=self.cut(g), bus=self.at(numbers[0], g), p_mw=p, q_mvar=q, **control, **size)

    def motor(self, m):
        numbers = self.places(m, 1)
        if numbers is None:
            return
        if not m.has("pgini"):
            self.lost(m, f"Asynchronous machines without an operating point. {CARRIES}")
            return
        count, sign = max(1, m.whole("ngnum", 1)), 1 if m.whole("i_mot", 1) == 1 else -1
        self.note("ASSUMED", "The power of an asynchronous machine is taken in MW and Mvar, as consumption when it is a motor. Its starting and fault data must be entered here", m)
        self.build.add("asynchronous_machines", m.name, off=self.cut(m), bus=self.at(numbers[0], m), p_mw=sign * count * m.number("pgini"), q_mvar=sign * count * m.number("qgini"))

    def reference(self):
        """PowerFactory picks a reference machine by itself when none is marked. The largest one is the usual choice."""
        size = {m.key: (m.ref("typ_id").number("sgn") if m.ref("typ_id") else 0) * max(1, m.whole("ngnum", 1)) for m in self.world["ElmSym"]}
        rows = {r["name"]: r for r in self.build.model["synchronous_machines"] if not r.get("out_of_service") and r["control"] == "voltage"}
        ranked = sorted((m for m in self.world["ElmSym"] if m.name in rows), key=lambda m: -size[m.key])
        if ranked:
            row = rows[ranked[0].name]
            row["control"] = "slack"
            row["va_setpoint_degree"] = self.build.solution.get(row["bus"]["terminal"], (1, 0))[1]
            self.note("ASSUMED", "The file marks no reference machine. The largest machine that holds its voltage is used", ranked[0])
