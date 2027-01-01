"""SPICE netlists, in and out, for a listed subset. Nothing is skipped silently: every card, model value and rule that has no
counterpart here is named with its line.

    read(text)   -> Imported(model, studies, notes)
    write(model) -> (text, notes)

Read: R C L K V I E G F H D Q M X, .model (D NPN PNP NMOS PMOS), .subckt, .param, .temp, .op, .dc, .ac, .tran, .end
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from qe_circuit.base import REGISTRY
from qe_circuit.compile import compile_model, decode, make_part
from qe_circuit.errors import CircuitError
from qe_circuit.lang import LanguageError, Workspace

SUFFIX = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "mil": 25.4e-6, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
NUMBER = re.compile(r"^([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)(meg|mil|[tgkmunpf])?[a-z]*$", re.I)
MAX_LINES, MAX_TEXT = 200_000, 20_000_000

DIODE = {"is": "saturation_current", "n": "emission", "rs": "series_resistance", "cjo": "junction_capacitance", "cj0": "junction_capacitance", "vj": "junction_potential", "pb": "junction_potential",
         "m": "grading", "mj": "grading", "tt": "transit_time", "bv": "breakdown_voltage", "ibv": "breakdown_current", "nbv": "breakdown_emission", "eg": "eg", "xti": "xti", "fc": "fc"}
BIPOLAR = {"is": "saturation_current", "bf": "forward_beta", "br": "reverse_beta", "nf": "forward_emission", "nr": "reverse_emission", "vaf": "forward_early", "va": "forward_early",
           "var": "reverse_early", "vb": "reverse_early", "ikf": "forward_knee", "ik": "forward_knee", "ikr": "reverse_knee", "ise": "leakage_be", "ne": "leakage_be_emission", "isc": "leakage_bc",
           "nc": "leakage_bc_emission", "rb": "base_resistance", "rc": "collector_resistance", "re": "emitter_resistance", "cje": "be_capacitance", "vje": "be_potential", "pe": "be_potential",
           "mje": "be_grading", "me": "be_grading", "cjc": "bc_capacitance", "vjc": "bc_potential", "pc": "bc_potential", "mjc": "bc_grading", "mc": "bc_grading", "tf": "forward_transit",
           "tr": "reverse_transit", "xtb": "beta_exponent", "eg": "eg", "xti": "xti", "fc": "fc"}
MOS = {"vto": "threshold", "vt0": "threshold", "kp": "transconductance", "lambda": "modulation", "gamma": "body_factor", "phi": "surface_potential", "rd": "drain_resistance", "rs": "source_resistance",
       "is": "body_saturation", "cbd": "cbd", "cbs": "cbs", "pb": "body_potential", "mj": "body_grading", "fc": "fc"}
INFINITE = {"vaf", "va", "var", "vb", "ikf", "ik", "ikr", "bv"}        # 0 or absent means without limit in this notation


@dataclass
class Imported:
    model: dict
    studies: list = field(default_factory=list)      # [{"study": "ac", ...}]
    temperature: float = 27.0
    notes: list = field(default_factory=list)        # [(line, text)]


class _Reader:
    def __init__(self, text, name):
        if len(text) > MAX_TEXT:
            raise CircuitError("NETLIST", "The netlist is longer than 20 MB", name, "$", "netlist")
        self.name, self.notes, self.studies, self.temperature = name, [], [], 27.0
        self.lines = self._join(text)
        self.parameters, self.scope = {"main": {}}, "main"           # values by the system in which they were given
        self.models, self.ports, self.labels, self.sweeps = {}, {}, {}, []

    @staticmethod
    def _join(text):
        """(number, card) with continuation lines joined and comments removed. The first line is always the title."""
        out, lines = [], text.splitlines()
        if len(lines) > MAX_LINES:
            raise CircuitError("NETLIST", f"Line {MAX_LINES + 1}: the netlist has {len(lines)} lines, and at most {MAX_LINES} are read. Nothing was taken from it", "netlist", f"line {MAX_LINES + 1}", "netlist")
        for number, line in enumerate(lines, 1):
            if number == 1:
                out.append((1, line.strip()))
                continue
            bare = re.split(r"\s;|^;|\s\$\s|^\$", line, maxsplit=1)[0].rstrip()
            if not bare.strip() or bare.lstrip().startswith("*"):
                continue
            if bare.lstrip().startswith("+") and len(out) > 1:
                out[-1] = (out[-1][0], out[-1][1] + " " + bare.lstrip()[1:].strip())
            else:
                out.append((number, bare.strip()))
        return out

    def fault(self, line, message):
        raise CircuitError("NETLIST", f"Line {line}: {message}", self.name, f"line {line}", "netlist")

    def note(self, line, message):
        self.notes.append((line, message))

    def number(self, text, line):
        """A value as the present system sees it: its own parameters come before those of the whole file."""
        t, known = text.strip(), self.parameters["main"] | self.parameters.get(self.scope, {})
        if t[:1] in "{'" and t[-1:] in "}'":
            try:
                workspace = Workspace([{"name": k, "value": v} for k, v in known.items()], None, "netlist")
                value = workspace.compute(re.sub(r"(?<![\w.])((?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(meg|mil|[tgkmunpfTGKMUNPF])\b", lambda m: repr(float(m[1]) * SUFFIX[m[2].lower()]), t[1:-1].lower()), "netlist", f"line {line}")
                return float(value)
            except (CircuitError, LanguageError, TypeError) as exc:
                self.fault(line, f"{text} has no value: {exc}")
        m = NUMBER.match(t)
        if m:
            return float(m[1]) * SUFFIX.get((m[2] or "").lower(), 1.0)
        if t.lower() in known:
            return known[t.lower()]
        self.fault(line, f"{text!r} is not a number")

    def words(self, card):
        """Splits at blanks, keeps {...} together, separates ( ) , = """
        card = re.sub(r"\s*=\s*", "=", card)
        return re.findall(r"\{[^}]*\}|'[^']*'|[^\s(),=]+=\{[^}]*\}|[^\s(),=]+='[^']*'|[^\s(),]+", card)

    def split(self, words):
        """(plain words, {name: value})"""
        plain, named = [], {}
        for w in words:
            key, eq, value = w.partition("=")
            if eq and w[0] not in "{'":
                named[key.lower()] = value
            else:
                plain.append(w)
        return plain, named

    # ---- the whole file ----------------------------------------------------------------------------------------------------------

    def read(self):
        title = self.lines[0][1] if self.lines else ""
        scopes, open_ = {"main": []}, ["main"]
        for line, card in self.lines[1:]:
            head = card.split()[0].lower()
            if head == ".subckt":
                plain, named = self.split(self.words(card)[1:])
                if len(open_) > 1:
                    self.fault(line, "a subcircuit inside a subcircuit is not read")
                if not plain:
                    self.fault(line, ".subckt needs a name")
                if named or any(w.lower() == "params:" for w in plain):
                    self.fault(line, "subcircuits with parameters are not read; write their values into the parts")
                name = plain[0].lower()
                if name in scopes:
                    self.fault(line, "main is the name of the whole circuit here; give the subcircuit another one" if name == "main" else f"the subcircuit {plain[0]} exists twice")
                seen = [_node(p) for p in plain[1:]]
                if "0" in seen:
                    self.fault(line, f"{plain[0]}: ground is known inside every subcircuit and cannot be one of its nodes")
                if len(set(seen)) < len(seen):
                    self.fault(line, f"{plain[0]}: a node is in the list twice")
                scopes[name], self.ports[name] = [], plain[1:]
                open_.append(name)
                self.scope = name
            elif head == ".ends":
                if len(open_) == 1:
                    self.fault(line, ".ends without .subckt")
                open_.pop()
                self.scope = open_[-1]
            elif head == ".end":
                break
            elif head == ".model":
                self._model(line, card, open_[-1])
            elif head in (".param", ".parameter"):
                for k, v in self.split(self.words(card)[1:])[1].items():
                    self.parameters.setdefault(self.scope, {})[k] = self.number(v, line)
            elif head.startswith("."):
                self._control(line, head, self.words(card))
            else:
                scopes[open_[-1]].append((line, card))
        if len(open_) > 1:
            self.fault(self.lines[-1][0], f".subckt {open_[-1]} has no .ends")
        self.system_ids = _names(scopes)
        self.port_ids = {name: {p: f"port-{i}" for p, i in _names(map(_node, ports)).items()} for name, ports in self.ports.items()}
        systems = [self._system(name, cards) for name, cards in scopes.items()]
        for study, source, line in self.sweeps:
            if source.lower() not in self.labels["main"] or source[0].lower() not in "vi":
                self.fault(line, f"there is no source {source}")
            study["target"] = f"{self.labels['main'][source.lower()]}.dc"
        solver = {"method": "trapezoidal", "stop_s": 1.0}
        for s in self.studies:
            if s["study"] == "transient":
                solver |= {"stop_s": s["stop_s"], "max_step_s": s["max_step_s"]}
        model = {"schema_version": "1.0.0", "model_id": self.name, "name": (title or self.name)[:200], "root_system": "main", "systems": systems, "solver": solver}
        return Imported(model, self.studies, self.temperature, self.notes)

    def _control(self, line, head, words):
        n = [w for w in words[1:]]
        if head == ".op":
            self.studies.append({"study": "operating_point"})
        elif head == ".temp":
            self.temperature = self.number(n[0], line) if n else 27.0
            if len(n) > 1:
                self.note(line, "only the first temperature is used")
        elif head == ".tran":
            if len(n) < 2:
                self.fault(line, ".tran needs a step and an end")
            given = any(w.lower() == "uic" for w in n)
            values = [self.number(w, line) for w in n if w.lower() != "uic"]
            step, stop = values[:2]
            longest = values[3] if len(values) > 3 else min(step, stop / 50) if step > 0 else stop / 50
            self.step = step
            if len(values) > 2 and values[2]:
                self.note(line, f"the record begins at 0 and not at {values[2]:g} s")
            self.studies.append({"study": "transient", "stop_s": stop, "max_step_s": longest, "start": "given" if given else "rest"})
        elif head == ".ac":
            if len(n) != 4 or n[0].lower() not in ("dec", "oct", "lin"):
                self.fault(line, "expected .ac dec|oct|lin points start stop")
            points, start, stop = int(self.number(n[1], line)), self.number(n[2], line), self.number(n[3], line)
            self.studies.append({"study": "ac", "spacing": n[0].lower(), "points": points, "start": start, "stop": stop})
        elif head == ".dc":
            if len(n) != 4:
                self.fault(line, "a .dc with one source is read: .dc source start stop step")
            a, b, c = (self.number(w, line) for w in n[1:])
            if c == 0 or (b - a) / c < 0 or (b - a) / c > 1e5:
                self.fault(line, "the step does not lead from start to stop in at most 100000 steps")
            self.sweeps.append((study := {"study": "dc_sweep", "target": n[0], "values": [a + k * c for k in range(int((b - a) / c + 1e-9) + 1)]}, n[0], line))
            self.studies.append(study)
        else:
            self.note(line, f"{head} is not read" + ("; paste the file into the netlist" if head in (".include", ".inc", ".lib") else ""))

    def _model(self, line, card, scope):
        plain, named = self.split(self.words(card)[1:])
        if len(plain) < 2:
            self.fault(line, ".model needs a name and a type")
        name, kind = plain[0].lower(), plain[1].lower()
        table = {"d": DIODE, "npn": BIPOLAR, "pnp": BIPOLAR, "nmos": MOS, "pmos": MOS}.get(kind)
        if table is None:
            self.note(line, f"models of type {kind.upper()} are not read; parts that use {plain[0]} are refused")
            self.models[(scope, name)] = (kind, None, line)
            return
        values, unread = {}, []
        for key, text in named.items():
            if key in ("level", "tnom", "tref"):
                value = self.number(text, line)
                if (key == "level" and value != 1) or (key != "level" and value != 27):
                    self.fault(line, f"{plain[0]}: {key.upper()} = {text}. Only level 1 and values at 27 degrees Celsius are read")
                continue
            if key in table:
                value = self.number(text, line)
                if key in INFINITE and value == 0:
                    continue
                values[table[key]] = value
            elif table is MOS and key in ("cgso", "cgdo", "cgbo", "tox", "uo", "u0"):
                values["_" + key] = self.number(text, line)
            else:
                unread.append(key.upper())
        if unread:
            self.note(line, f"model {plain[0]}: {', '.join(sorted(unread))} have no counterpart here and are left out")
        if table is MOS:
            values.setdefault("threshold", 0.0)
            mobility = values.pop("_uo", values.pop("_u0", None))
            oxide = values.pop("_tox", None)
            if "transconductance" not in values:
                if not mobility or not oxide:
                    self.fault(line, f"{plain[0]}: KP is missing, or UO and TOX to compute it")
                # K' = mobility (cm^2/Vs) times oxide capacitance; SiO2 has 3.9 times the permittivity 8.8542e-12 F/m of vacuum (Sedra and Smith, appendix A).
                values["transconductance"] = mobility * 1e-4 * 3.9 * 8.8541878e-12 / oxide
            values["polarity"] = kind[0]
        elif table is BIPOLAR:
            values["polarity"] = kind
        self.models[(scope, name)] = (kind, values, line)

    def find_model(self, scope, name, line, kinds):
        found = self.models.get((scope, name.lower())) or self.models.get(("main", name.lower()))
        if found is None:
            self.fault(line, f"there is no .model {name}")
        if found[1] is None or found[0] not in kinds:
            self.fault(line, f"model {name} is of type {found[0].upper()}, expected {' or '.join(k.upper() for k in kinds)}")
        return dict(found[1])

    # ---- one system ---------------------------------------------------------------------------------------------------------------

    def _system(self, name, cards):
        elements, joins, taken, lines, self.scope = [], {}, set(), {}, name
        labels = self.labels[name] = _names([self.words(card)[0] for _, card in cards], {"ground"})

        def add(line, label, kind, fields, ends, **extra):
            if label.lower() in taken:
                self.fault(line, f"{label} exists twice")
            taken.add(label.lower())
            identity = labels[label.lower()]
            if identity != _clean(label):
                self.note(line, f"{label} is called {identity} here, because another part has the name {_clean(label)}")
            elements.append({"id": identity, "type": kind, "parameters": fields, **extra})
            for terminal, node in ends:
                lines.setdefault(_node(node), (line, node))
                joins.setdefault(_node(node), []).append({"element": identity, "port": terminal})
        sensed, coupled, coils = {}, {}, {}
        for line, card in cards:
            words = self.words(card)
            letter = words[0][0].lower()
            if letter in "fh" and len(words) > 3:
                sensed.setdefault(words[3].lower(), []).append(words[0])
            if letter == "k" and len(words) > 3:
                for w in words[1:3]:
                    if w.lower() in coupled:
                        self.fault(line, f"{w} is coupled twice; pairs of coils are read")
                    coupled[w.lower()] = words[0]
            if letter == "l" and len(words) > 3:
                coils[words[0].lower()] = (line, words)
        for line, card in cards:
            words = self.words(card)
            label, letter = words[0], words[0][0].lower()
            plain, named = self.split(words[1:])

            def need(count, what, plain=plain, line=line, label=label):
                if len(plain) < count:
                    self.fault(line, f"{label}: expected {what}")
            if letter in "rcl":
                need(3, "two nodes and a value")
                kind, key = {"r": ("resistor", "resistance"), "c": ("capacitor", "capacitance"), "l": ("inductor", "inductance")}[letter]
                if letter == "l" and label.lower() in coupled:
                    continue
                fields = {key: self.number(plain[2], line)}
                if letter == "r":
                    tc = [self.number(v, line) for v in re.split(r"[, ]+", named.pop("tc"))] if "tc" in named else []
                    fields |= dict(zip(("tc1", "tc2"), tc, strict=False)) | {k: self.number(named.pop(k), line) for k in ("tc1", "tc2") if k in named}
                    if len(tc) == 1 and len(plain) > 3:       # TC=a,b was split at the comma
                        fields["tc2"] = self.number(plain.pop(3), line)
                if "ic" in named and letter != "r":
                    fields["initial"] = self.number(named.pop("ic"), line)
                self._rest(line, label, plain[3:], named)
                add(line, label, kind, fields, zip(("p", "n"), plain, strict=False))
            elif letter == "k":
                need(3, "two coils and a coupling")
                (la, a), (lb, b) = (coils.get(w.lower()) or self.fault(line, f"there is no coil {w}") for w in plain[:2])
                fields = {"inductance_1": self.number(a[3], la), "inductance_2": self.number(b[3], lb), "coupling": self.number(plain[2], line)}
                for k, (w, at) in enumerate(((a, la), (b, lb)), 1):
                    more, own = self.split(w[4:])
                    if "ic" in own:
                        fields[f"initial_{k}"] = self.number(own.pop("ic"), at)
                    self._rest(at, w[0], more, own)
                self._rest(line, label, plain[3:], named)
                self.note(line, f"{a[0]} and {b[0]} are read as one part {label}")
                add(line, label, "coupled_inductors", fields, zip(("p1", "n1", "p2", "n2"), (a[1], a[2], b[1], b[2]), strict=True))
            elif letter in "vi":
                need(2, "two nodes")
                fields = self._source(line, label, plain[2:], named, words)
                end = plain[1]
                for reader in sensed.get(label.lower(), []) if letter == "v" else []:       # the current of this source is read: the readers sit in series
                    joins.setdefault(f"{label.lower()} {reader.lower()}", [])          # no node of a file has a blank in its name
                    end = f"{label.lower()} {sensed[label.lower()][0].lower()}"
                add(line, label, "voltage_source" if letter == "v" else "current_source", fields, (("p", plain[0]), ("n", end)))
            elif letter in "eg":
                need(5, "four nodes and a value" if not named else "a plain factor; expressions and tables are not read")
                self._rest(line, label, plain[5:], named)
                add(line, label, "vcvs" if letter == "e" else "vccs", {"gain" if letter == "e" else "transconductance": self.number(plain[4], line)}, zip(("p", "n", "cp", "cn"), plain, strict=False))
            elif letter in "fh":
                need(4, "two nodes, a voltage source and a value")
                chain, back = sensed[plain[2].lower()], next((self.words(c)[2] for _, c in cards if c.split()[0].lower() == plain[2].lower()), None)
                if back is None or plain[2][0].lower() != "v":
                    self.fault(line, f"there is no voltage source {plain[2]} here")
                k = chain.index(label)
                nodes = [f"{plain[2].lower()} {r.lower()}" for r in chain] + [back]
                self._rest(line, label, plain[4:], named)
                add(line, label, "cccs" if letter == "f" else "ccvs", {"gain" if letter == "f" else "transresistance": self.number(plain[3], line)}, (("p", plain[0]), ("n", plain[1]), ("cp", nodes[k]), ("cn", nodes[k + 1])))
            elif letter == "d":
                need(3, "two nodes and a model")
                fields = self.find_model(name, plain[2], line, ("d",))
                if len(plain) > 3 or "area" in named:
                    fields["area"] = self.number(named.pop("area", None) or plain[3], line)
                self._rest(line, label, plain[4:], named)
                add(line, label, "diode", fields, zip(("p", "n"), plain, strict=False))
            elif letter == "q":
                need(4, "three nodes and a model")
                nodes, rest = plain[:3], plain[3:]
                if len(rest) > 1 and (name, rest[0].lower()) not in self.models and ("main", rest[0].lower()) not in self.models:
                    self.note(line, f"{label}: the substrate at {rest[0]} is left out")
                    rest = rest[1:]
                fields = self.find_model(name, rest[0], line, ("npn", "pnp"))
                if len(rest) > 1 or "area" in named:
                    fields["area"] = self.number(named.pop("area", None) or rest[1], line)
                self._rest(line, label, rest[2:], named)
                add(line, label, "bjt", fields, zip(("c", "b", "e"), nodes, strict=True))
            elif letter == "m":
                need(5, "four nodes and a model")
                fields = self.find_model(name, plain[4], line, ("nmos", "pmos"))
                if ("w" in named) != ("l" in named) or ("w" not in named and any(k in fields for k in ("_cgso", "_cgdo", "_cgbo"))):
                    self.fault(line, f"{label}: W and L are needed together")
                w, h = (self.number(named.pop(k, "1"), line) for k in ("w", "l"))
                fields |= {"width": w, "length": h}
                for key, port, size in (("_cgso", "cgs", w), ("_cgdo", "cgd", w), ("_cgbo", "cgb", h)):
                    if key in fields:
                        fields[port] = fields.pop(key) * size
                self._rest(line, label, plain[5:], named)
                add(line, label, "mosfet", fields, zip(("d", "g", "s", "b"), plain, strict=False))
            elif letter == "x":
                need(1, "nodes and the name of a subcircuit")
                inner = plain[-1].lower()
                if inner not in self.ports:
                    self.fault(line, f"there is no .subckt {plain[-1]}")
                if len(plain) - 1 != len(self.ports[inner]):
                    self.fault(line, f"{label} joins {len(plain) - 1} nodes, {plain[-1]} has {len(self.ports[inner])}")
                self._rest(line, label, [], named)
                add(line, label, "subsystem", {}, zip(self.port_ids[inner].values(), plain[:-1], strict=True), system=self.system_ids[inner])
            else:
                self.fault(line, f"{label}: parts that begin with {letter.upper()} are not read. Read are R C L K V I E G F H D Q M X")
        for port in self.ports.get(name, []):
            identity = self.port_ids[name][_node(port)]
            elements.append({"id": identity, "type": "connector", "parameters": {}})
            joins.setdefault(_node(port), []).append({"element": identity, "port": "t"})
        if "0" in joins:
            elements.append({"id": "ground", "type": "ground", "parameters": {}})
            joins["0"].append({"element": "ground", "port": "t"})
        nodes = _names(joins)
        for n, (line, text) in lines.items():
            if nodes[n] != _clean(n.replace(" ", "-")):
                self.note(line, f"the node {text} is called {nodes[n]} here, because another node has the name {_clean(n)}")
        return {"id": self.system_ids[name], "elements": elements, "nodes": [{"id": nodes[n], "kind": "electrical", "terminals": ends} for n, ends in joins.items() if ends]}

    def _rest(self, line, label, plain, named):
        named = {k: v for k, v in named.items() if not (k == "m" and v == "1")}
        if plain or named:
            self.note(line, f"{label}: {', '.join([*plain, *(f'{k.upper()}={v}' for k, v in named.items())])} is left out")

    def _source(self, line, label, plain, named, words):
        fields, k = {}, 0
        names = {"sin", "pulse", "pwl", "exp", "sffm", "am"}

        def numbers(k):
            out = []
            while k < len(plain) and plain[k].lower() not in names | {"dc", "ac"}:
                out.append(self.number(plain[k], line))
                k += 1
            return out, k
        given = None
        while k < len(plain):
            word = plain[k].lower()
            if word == "dc":
                v, k = numbers(k + 1)
                given = v[0] if v else 0.0
            elif word == "ac":
                v, k = numbers(k + 1)
                fields["ac"] = v[0] if v else 1.0
                if len(v) > 1:
                    fields["ac_phase"] = math.radians(v[1])
            elif word in names:
                v, k = numbers(k + 1)
                fields |= self._wave(line, label, word, v)
            else:
                v, k = numbers(k)
                given = v[0]
        if given is not None and "shape" not in fields:
            fields["dc"] = given
        elif given is not None:
            wave = REGISTRY["voltage_source"]("x", {n: s.default for n, s in REGISTRY["voltage_source"].P.items()} | fields)
            if wave.shape_.value(0.0, False) != given:
                self.note(line, f"{label}: DC {given:g} is left out, because the value of the {fields['shape']} at the start counts here also at rest")
        self._rest(line, label, [], named)
        return fields

    def _wave(self, line, label, word, v):
        if word == "sin":
            if len(v) > 6:
                self.note(line, f"{label}: the values after the phase of SIN are left out")
            v = [*v, *[0.0] * (6 - len(v))]
            return {"shape": "sine", "dc": v[0], "amplitude": v[1], "frequency": v[2], "delay": v[3], "damping": v[4], "phase": math.radians(v[5])}
        if word == "pulse":
            if len(v) < 2:
                self.fault(line, f"{label}: a pulse needs two values")
            if len(v) > 7:
                self.note(line, f"{label}: the values after the period of the pulse are left out; the pulses go on until the end")
            step = self._step()
            low, high, delay, rise, fall, width, period = [*v[:7], *[None] * (7 - len(v[:7]))]
            slow = step or 0.0
            out = {"shape": "pulse", "low": low, "high": high, "delay": delay or 0.0, "rise": rise or slow, "fall": fall or slow}
            if not rise or not fall:
                self.note(line, f"{label}: a rise or fall of 0 is taken as the step of .tran, {slow:g} s, as SPICE does")
            if width:
                out["width"] = width
            if period:
                out["period"] = period
            return out
        if word == "pwl":
            if len(v) < 2 or len(v) % 2:
                self.fault(line, f"{label}: PWL needs pairs of time and value")
            return {"shape": "table", "points": [[v[i], v[i + 1]] for i in range(0, len(v), 2)]}
        self.fault(line, f"{label}: the source form {word.upper()} is not read; use SIN, PULSE or PWL")

    def _step(self):
        for line, card in self.lines[1:]:
            words = self.words(card)
            if words[0].lower() == ".tran" and len(words) > 1:
                return self.number(words[1], line)
        return None


def _clean(name):
    out = re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:118]
    return out if re.match(r"[A-Za-z0-9_]", out) else "_" + out


def _node(text):
    """The name of a node as the file means it: capital letters make no difference, and ground has two names."""
    return "0" if text.lower() in ("0", "gnd") else text.lower()


def _names(texts, taken=()):
    """{text in small letters: a name of its own that a model allows}. Names that need no change keep theirs, whatever comes before them."""
    texts, taken = list(dict.fromkeys(texts)), {t.lower() for t in taken}
    clean = {t: _clean(t.replace(" ", "-")) for t in texts}
    found = {t: _free(clean[t], taken) for t in sorted(texts, key=lambda t: clean[t] != t)}
    return {t.lower(): found[t] for t in texts}             # in the order that was given: the nodes of a subcircuit are joined by their place


def read(text, name="netlist"):
    return _Reader(text, _clean(name) or "netlist").read()


def write(model):
    """(netlist, notes): the circuit without hierarchy. Parts without a counterpart are named and make the text incomplete."""
    ir = compile_model(model)
    if ir["blocks"]:
        raise CircuitError("MIXED_MODEL", "Signal blocks have no place in a netlist", ir["blocks"][0]["path"], "type")
    from .system import System, short
    s = System(ir)
    names, notes, cards, models = {}, [], [], []
    taken = {"0", "gnd"}                      # SPICE does not see the difference between R1 and r1, and it knows ground by two names
    for node, k in s.node.items():
        names[k] = "0" if k == s.size else _free(re.sub(r"[^A-Za-z0-9_]", "_", short(node)), taken)
    taken = set()

    def f(v):
        return repr(float(v)) if math.isfinite(v) else "0"

    def lost(part, p, *fields):
        """A note for each of these fields that holds something else than its usual value."""
        notes.extend((part.path, f"{k} has no counterpart and is left out") for k in fields if p[k] != REGISTRY[part.type].P[k].default)
    for item in ir["parts"]:
        part = make_part(item)
        p, at = {k: decode(v) for k, v in item["parameters"].items()}, s.index[part.path]
        label = re.sub(r"[^A-Za-z0-9_]", "_", short(part.path))

        def card(letter, *rest, at=at, part=part, label=label, terminals=None):
            nodes = [names[at[t]] for t in (terminals or part.terminals)]
            wanted = label if label[0].upper() == letter else f"{letter}{label}"
            name = _free(wanted, taken)
            if name != wanted:
                notes.append((part.path, f"is called {name} in the netlist, because {wanted} is the name of another part there"))
            cards.append(" ".join([name, *nodes, *rest]))
        kind = part.type
        if kind == "ground":
            continue
        # The load of an instrument is written as parts; what it shows has no card.
        pairs, inner = getattr(part, "loads", ()), getattr(part, "drop", 0.0)
        for k, (a, b) in enumerate(pairs):
            if part.g_load:
                card("R", f(1 / part.g_load), terminals=(a, b), label=f"{label}_load{k + 1}")
            if part.c_load:
                card("C", f(part.c_load), terminals=(a, b), label=f"{label}_input{k + 1}")
        if kind in ("voltmeter", "oscilloscope", "bode_plotter"):
            continue
        if inner:
            notes.append((part.path, f"is written without its inner resistance of {inner:g} ohm"))
        if kind in ("resistor", "capacitor", "inductor"):
            lost(part, p, "tolerance")
        if kind == "resistor":
            card("R", f(p["resistance"]), *([f"TC={f(p['tc1'])},{f(p['tc2'])}"] if p["tc1"] or p["tc2"] else []))
        elif kind in ("capacitor", "inductor"):
            card("C" if kind == "capacitor" else "L", f(p["capacitance" if kind == "capacitor" else "inductance"]), *([f"IC={f(p['initial'])}"] if not math.isnan(p["initial"]) else []))
        elif kind == "coupled_inductors":
            for k in ("1", "2"):
                first = p[f"initial_{k}"]
                card("L", f(p[f"inductance_{k}"]), *([f"IC={f(first)}"] if not math.isnan(first) else []), terminals=(f"p{k}", f"n{k}"), label=f"{label}_{k}")
            a, b = (x.split()[0] for x in cards[-2:])
            cards.append(f"{_free('K' + label, taken)} {a} {b} {f(p['coupling'])}")
        elif kind in ("ammeter", "power_meter"):
            card("V", "0", terminals=("p", "n"))
        elif kind in ("voltage_source", "signal_generator", "current_source"):
            card("I" if kind[0] == "c" else "V", _wave_text(p, f))
            if p["shape"] == "pulse":
                notes.extend((part.path, f"{k} = 0 is written, and SPICE takes {instead} for it") for k, instead in (("rise", "the step of .tran"), ("fall", "the step of .tran"), ("width", "the length of the run")) if p[k] == 0)
        elif kind == "vcvs":
            card("E", f(p["gain"]))
        elif kind == "vccs":
            card("G", f(p["transconductance"]))
        elif kind in ("cccs", "ccvs"):
            card("V", "0", terminals=("cp", "cn"), label=label + "_sense")
            sense = cards[-1].split()[0]
            card("F" if kind == "cccs" else "H", sense, f(p["gain" if kind == "cccs" else "transresistance"]), terminals=("p", "n"))
        elif kind in ("diode", "bjt", "mosfet"):
            table, letter, word = {"diode": (DIODE, "D", "D"), "bjt": (BIPOLAR, "Q", p.get("polarity", "").upper()), "mosfet": (MOS, "M", f"{p.get('polarity', '')}mos".upper())}[kind]
            values, done = [], set()
            for key, name in table.items():
                if name in done or name not in p:
                    continue
                done.add(name)
                if math.isfinite(p[name]) and p[name] != REGISTRY[kind].P[name].default or name in ("saturation_current", "threshold", "transconductance"):
                    values.append(f"{key.upper()}={f(p[name])}")
            extra = []
            if kind == "mosfet":
                extra = [f"W={f(p['width'])}", f"L={f(p['length'])}"]
                values += [f"{key}={f(p[c] / p[size])}" for key, c, size in (("CGSO", "cgs", "width"), ("CGDO", "cgd", "width"), ("CGBO", "cgb", "length")) if p[c]]
            elif p["area"] != 1:
                extra = [f(p["area"])]
            kinds = _free(f"m_{label}", taken)
            card(letter, kinds, *extra)
            models.append(f".model {kinds} {word} ({' '.join(values)})")
            lost(part, p, "temperature_offset", *(("mobility_exponent", "eg", "xti") if kind == "mosfet" else ()))
        else:
            notes.append((part.path, f"{part.title} has no counterpart in the subset; the netlist is not complete without it"))
            cards.append(f"* MISSING: {short(part.path)}, {part.title}")
    solver = ir["solver"]
    head = [model["name"].replace("\n", " ") or model["model_id"], "* Written by Quantic Studio"]
    stop = float(solver["stop_s"])
    if solver.get("start_s"):
        notes.append((ir["model_id"], f"start_s = {f(solver['start_s'])} has no counterpart: the run of the netlist begins at 0"))
    return "\n".join([*head, *cards, *models, f".tran {f(solver.get('max_step_s', stop / 50))} {f(stop)} 0 {f(solver.get('max_step_s', stop / 50))}", ".end"]) + "\n", notes


def _free(name, taken):
    """The name, or with a number behind it the first one that is free. Capital letters make no difference."""
    out, k = name, 1
    while out.lower() in taken:
        k += 1
        out = f"{name}_{k}"
    taken.add(out.lower())
    return out


def _wave_text(p, f):
    out = []
    if p["shape"] == "constant":
        out.append(f"DC {f(p['dc'])}")
    elif p["shape"] == "sine":
        out.append(f"SIN({f(p['dc'])} {f(p['amplitude'])} {f(p['frequency'])} {f(p['delay'])} {f(p['damping'])} {f(math.degrees(p['phase']))})")
    elif p["shape"] == "pulse":
        more = [p["width"], p["period"]] if math.isfinite(p["period"]) else [p["width"]] if math.isfinite(p["width"]) else []
        out.append(f"PULSE({' '.join(f(v) for v in [p['low'], p['high'], p['delay'], p['rise'], p['fall'], *more])})")
    else:
        out.append(f"PWL({' '.join(f(v) for row in p['points'] for v in row)})")
    if p["ac"]:
        out.append(f"AC {f(p['ac'])} {f(math.degrees(p['ac_phase']))}")
    return " ".join(out)
