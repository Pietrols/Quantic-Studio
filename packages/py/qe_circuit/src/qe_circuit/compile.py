"""From a model to the compiled form (IR) that the engine runs.

    model --> check --> open up the hierarchy --> widths --> order by direct dependence --> IR (plain JSON)

The IR keeps the path of every element, such as main/drive/gain, so each message can name its place in the drawing.
The same model always gives the same IR.
"""
from __future__ import annotations

import math
from fractions import Fraction

from qe_core.simulation import fingerprint, validate_model

from . import library  # noqa: F401  (fills the catalogue)
from .base import TRIGGERED, Block, Element, lookup, resolve
from .errors import CircuitError
from .lang import Workspace
from .lang.workspace import declared_unit

IR_VERSION = "1.0.0"


class ModelFault(CircuitError):
    """The contract check failed: all findings together."""

    def __init__(self, diagnostics):
        first = diagnostics[0]
        ref = first.element_ref or {}
        super().__init__(first.code, first.message, ref.get("element_id", "$"), ref.get("field", "$"), ref.get("element_type", "model"))
        self.diagnostics = diagnostics


def inner_ports(system):
    ports = {}
    for element in system["elements"]:
        if element["type"] == "inport":
            ports[element["id"]] = "input"
        elif element["type"] == "outport":
            ports[element["id"]] = "output"
        elif element["type"] == "connector":
            ports[element["id"]] = element.get("parameters", {}).get("kind", "electrical")
        elif element["type"] in ("enable", "trigger"):
            ports[element["id"]] = "input"
    return ports


def describe(element, model):
    """{port: kind} of an element, for the contract check."""
    if element["type"] == "subsystem":
        system = next((s for s in model["systems"] if s["id"] == element.get("system")), None)
        if system is None:
            raise CircuitError("MISSING_LINK", "A subsystem needs the ID of its system", element["id"], "system")
        return inner_ports(system)
    cls = lookup(element["type"], element["id"])
    raw = {k: s.default for k, s in cls.P.items()} | element.get("parameters", {})
    inputs, outputs, terminals = cls.ports(raw)
    return dict.fromkeys(inputs, "input") | dict.fromkeys(outputs, "output") | dict(terminals)


class _Flat:
    """The model without hierarchy: elements by path, the source of every input, and the joined terminals."""

    def __init__(self, model):
        self.systems = {s["id"]: s for s in model["systems"]}
        self.elements, self.feeds, self.group = {}, {}, {}
        self.node_names, self.guards = {}, {}
        self.faults = []                          # fields of elements: all of them are told together
        root = Workspace(model.get("parameters", []), None, model["model_id"])
        self.open(self.systems[model["root_system"]], root, model["root_system"], ())
        if self.faults:
            raise ModelFault(self.faults)

    def open(self, system, outer, path, guards):
        workspace = outer.child(system.get("parameters", []), path) if system.get("parameters") else outer
        own = tuple(f"{path}/{e['id']}" for e in system["elements"] if e["type"] in ("enable", "trigger"))
        if own and "/" not in path:
            raise CircuitError("PORT_WITHOUT_PARENT", "enable and trigger belong inside a subsystem", own[0], "type")
        outside, guards = guards, (*guards, *own)
        for element in system["elements"]:
            here = f"{path}/{element['id']}"
            if element["type"] == "subsystem":
                self.subsystem(element, workspace, here, guards)
                continue
            try:
                cls = lookup(element["type"], here)
                self.elements[here] = cls(here, resolve(cls, element, workspace, here))
            except CircuitError as exc:
                self.faults.append(exc.diagnostic())
                continue
            depends = outside if element["type"] in ("enable", "trigger") else guards
            if depends:
                self.guards[here] = depends
        for line in system.get("lines", []):
            source = (f"{path}/{line['from']['element']}", line["from"]["port"])
            for end in line["to"]:
                self.feeds[(f"{path}/{end['element']}", end["port"])] = source
        for node in system.get("nodes", []):
            ends = [(f"{path}/{e['element']}", e["port"]) for e in node["terminals"]]
            for end in ends:
                self.join(ends[0], end)
            if ends:
                self.node_names.setdefault(ends[0], f"{path}/{node['id']}")

    def subsystem(self, element, workspace, here, guards):
        system = self.systems[element["system"]]
        names = {p["name"]: p for p in system.get("parameters", [])}
        given = element.get("parameters", {})
        for name in given:
            if name not in names:
                raise CircuitError("UNKNOWN_FIELD", f"System {system['id']!r} has no parameter {name!r}; it has: {', '.join(names) or 'none'}", here, name)
        # The caller's values are computed in the caller's workspace.
        values = [{**p, "value": workspace.field(given[n], _base_unit(p), here, n), "computed": True} if n in given else p for n, p in names.items()]
        self.open({**system, "parameters": values}, workspace, here, guards)

    def find(self, end):
        while self.group.get(end, end) != end:
            end = self.group[end]
        return end

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        self.group.setdefault(a, a)
        self.group.setdefault(b, b)
        if a != b:
            self.group[max(a, b)] = min(a, b)

    def source(self, end):
        """The block output that feeds an input, looking through the ports of subsystems."""
        for _ in range(10_000):
            if end not in self.feeds:
                return None
            path, port = self.feeds[end]
            element = self.elements.get(path)
            if element is None:                       # output of a subsystem: go in
                end = (f"{path}/{port}", "in")
            elif element.type == "inport":            # go out to the input of the subsystem
                parent, _, name = path.rpartition("/")
                end = (parent, name)
            else:
                return path, port
        raise CircuitError("SIGNAL_LOOP", "Ports of subsystems feed each other without a block between them", end[0], end[1])


def _base_unit(parameter):
    from qe_core.units import _REGISTRY
    return str(_REGISTRY.Quantity(1.0, declared_unit(parameter)).to_base_units().units) if declared_unit(parameter) else "1"


def _encode(value):
    if isinstance(value, float) and math.isinf(value):
        return "inf" if value > 0 else "-inf"
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


def decode(value):
    if value in ("inf", "-inf"):
        return float(value)
    return [decode(v) for v in value] if isinstance(value, list) else value


def compile_model(model):
    diagnostics = validate_model(model, describe)
    if diagnostics:
        raise ModelFault(diagnostics)
    flat = _Flat(model)
    signals, index = [], {}
    blocks = {p: e for p, e in flat.elements.items() if isinstance(e, Block) and e.type not in ("inport", "outport")}
    parts = {p: e for p, e in flat.elements.items() if not isinstance(e, Block) and e.type != "connector"}
    top = model["root_system"]
    for path, element in flat.elements.items():
        if element.type in ("inport", "outport") and path.count("/") == 1:
            raise CircuitError("PORT_WITHOUT_PARENT", f"{element.type} belongs inside a subsystem; {top!r} is the root", path, "type")
    for path in sorted([*blocks, *parts]):
        for port in flat.elements[path].outputs:
            index[(path, port)] = len(signals)
            signals.append({"path": path, "port": port})
    inputs, waiting, loose = {}, {}, []
    for path in sorted([*blocks, *parts]):
        row = []
        for port in flat.elements[path].inputs:
            # A condition is a port of its subsystem: its line ends outside.
            source = flat.source(tuple(path.rsplit("/", 1)) if blocks.get(path) and blocks[path].type in ("enable", "trigger") else (path, port))
            if source is None:
                loose.append(CircuitError("UNCONNECTED_INPUT", f"Input {port!r} has no line", path, port).diagnostic())
                continue
            row.append(index[source])
        inputs[path] = row
    if loose:
        raise ModelFault(loose)
    waiting = _widths(blocks, parts, inputs, index, signals)
    for path, block in blocks.items():
        block.setup([signals[i]["width"] for i in inputs[path]])
    for path, block in blocks.items():
        _check_condition(flat, path, block)
    for path in parts:
        for port, i in zip(parts[path].inputs, inputs[path], strict=True):
            if signals[i]["width"] != 1:
                raise CircuitError("SIGNAL_WIDTH", f"{port} must be one value, the line carries {signals[i]['width']}", path, port)
    schedule, loops = _order(blocks, inputs, index)
    record = _records(model, flat, index, signals)
    ir = {"ir_version": IR_VERSION, "model_id": model["model_id"], "model_sha256": fingerprint(model),
          "blocks": [{"path": p, "type": b.type, "parameters": {k: _encode(v) for k, v in b.p.items()}, "inputs": inputs[p],
                      "outputs": [index[(p, o)] for o in b.outputs], "sample": _sample(b),
                      **({"guards": list(flat.guards[p])} if p in flat.guards else {})} for p, b in sorted(blocks.items())],
          "parts": [{"path": p, "type": e.type, "parameters": {k: _encode(v) for k, v in e.p.items()}, "inputs": inputs[p],
                     "outputs": [index[(p, o)] for o in e.outputs]} for p, e in sorted(parts.items())],
          "nodes": _nodes(flat), "signals": signals, "schedule": schedule, "loops": loops, "record": record,
          "solver": dict(sorted(model["solver"].items()))}
    if waiting:
        raise CircuitError("SIGNAL_WIDTH", "The width of a signal cannot be determined", waiting[0], "outputs")
    return ir


def _check_condition(flat, path, block):
    triggers = [g for g in flat.guards.get(path, ()) if flat.elements[g].type == "trigger"]
    if block.sampled and block.p["sample_time"] == TRIGGERED and not triggers:
        raise CircuitError("SAMPLE_TIME", "Only a block inside a triggered subsystem can take its samples from the trigger", path, "sample_time")
    if triggers and (block.x0 or (block.sampled and block.p["sample_time"] != TRIGGERED)):
        raise CircuitError("CONTINUOUS_IN_TRIGGERED", "A triggered subsystem runs at its trigger only, so it holds no continuous state and no sample time of its own; "
                           "use sample_time 'trigger'", path, "type")


def _sample(block):
    if not block.sampled or block.p["sample_time"] == TRIGGERED:
        return None
    return {"period": block.p["sample_time"], "offset": block.p.get("offset", "0")}


def _widths(blocks, parts, inputs, index, signals):
    for path, part in parts.items():
        for port in part.outputs:
            signals[index[(path, port)]]["width"] = 1
    open_blocks, assumed = dict(sorted(blocks.items())), False
    while open_blocks:
        progress = False
        for path, block in list(open_blocks.items()):
            widths = block.shape([signals[i].get("width") for i in inputs[path]])
            for port, width in zip(block.outputs, widths, strict=True):
                slot = signals[index[(path, port)]]
                if width is not None and slot.get("width") != width:
                    slot["width"], progress = width, True
            if None not in widths and all("width" in signals[i] for i in inputs[path]):
                del open_blocks[path]
                progress = True
        if not progress:
            if assumed:
                return list(open_blocks)
            assumed = True   # only loops are left: a signal in a loop without a wide source is one value
            for path in open_blocks:
                for port in blocks[path].outputs:
                    signals[index[(path, port)]].setdefault("width", 1)
    for path, block in blocks.items():   # a loop may have assumed too little: every block must agree with its inputs
        widths = block.shape([signals[i]["width"] for i in inputs[path]])
        for port, width in zip(block.outputs, widths, strict=True):
            if width != signals[index[(path, port)]]["width"]:
                raise CircuitError("SIGNAL_WIDTH", f"Output {port!r} has {width} values where {signals[index[(path, port)]]['width']} were expected in a loop", path, port)
    return []


def _order(blocks, inputs, index):
    """Strongly connected groups of the direct dependences, in an order that computes every input first (Tarjan 1972)."""
    producer = {}
    for path, block in blocks.items():
        for port in block.outputs:
            producer[index[(path, port)]] = path
    needs = {}
    for path, block in blocks.items():
        direct = range(len(block.inputs)) if block.direct is None else sorted(block.direct)
        needs[path] = sorted({producer[s] for s in (inputs[path][k] for k in direct) if s in producer})
    number, low, stack, on_stack, groups = {}, {}, [], set(), []
    for root in sorted(blocks):
        if root in number:
            continue
        work = [(root, iter(needs[root]))]
        number[root] = low[root] = len(number)
        stack.append(root)
        on_stack.add(root)
        while work:
            path, rest = work[-1]
            for other in rest:
                if other not in number:
                    number[other] = low[other] = len(number)
                    stack.append(other)
                    on_stack.add(other)
                    work.append((other, iter(needs[other])))
                    break
                if other in on_stack:
                    low[path] = min(low[path], number[other])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[path])
                if low[path] == number[path]:
                    group = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        group.append(member)
                        if member == path:
                            break
                    groups.append(group)
    position = {p: i for i, p in enumerate(sorted(blocks))}
    schedule, loops = [], []
    for group in groups:
        path = group[0]
        if len(group) == 1 and path not in needs[path]:
            schedule.append(position[path])
            continue
        members = _loop_order(group, needs)
        done, tear = set(), []
        for member in members:   # a signal used before it is computed is an unknown of the loop
            block = blocks[member]
            direct = range(len(block.inputs)) if block.direct is None else block.direct
            for signal in (inputs[member][k] for k in direct):
                if producer.get(signal) in group and producer[signal] not in done and signal not in tear:
                    tear.append(signal)
            done.add(member)
        schedule.append(-1 - len(loops))
        loops.append({"blocks": [position[m] for m in members], "unknowns": sorted(tear)})
    return schedule, loops


def _loop_order(group, needs):
    """Depth first from the alphabetically first block, so that few signals are used before they are computed."""
    inside, seen, out = set(group), set(), []
    for root in sorted(group):
        work = [(root, False)]
        while work:
            path, ready = work.pop()
            if ready:
                out.append(path)
            elif path not in seen:
                seen.add(path)
                work.append((path, True))
                work += [(o, False) for o in reversed(needs[path]) if o in inside and o not in seen]
    return out


def _records(model, flat, index, signals):
    asked = model.get("record")
    rows = []
    if asked is None:   # without a list: what the scopes show
        for path, element in sorted(flat.elements.items()):
            if element.type == "scope":
                source = flat.source((path, "in"))
                rows.append((element.p["label"] or "/".join(path.split("/")[1:]), source))
    for item in asked or []:
        path = "/".join(x for x in (item.get("system_path", model["root_system"]), item["element"]) if x)
        source = (path, item["port"])
        element = flat.elements.get(path)
        if element is not None and not isinstance(element, Block) and element.terminals and source not in index:
            rows.append((item.get("label") or f"{item['port']}({'/'.join(path.split('/')[1:])})", None, [path, item["port"]]))
            continue
        if source not in index:       # an input: what feeds it; an output of a subsystem: what feeds its inner port
            source = flat.source(source if path in flat.elements else (f"{path}/{item['port']}", "in")) or source
        if source not in index:
            raise CircuitError("MISSING_LINK", f"No signal {item['port']!r} at {path!r} to record", path, item["port"], "record")
        rows.append((item.get("label") or "/".join(path.split("/")[1:]) + "." + item["port"], source))
    out, seen = [], {}
    for label, source, *probe in rows:
        seen[label] = seen.get(label, 0) + 1
        label = label if seen[label] == 1 else f"{label} ({seen[label]})"
        if probe:
            out.append({"label": label, "probe": probe[0]})
            continue
        element = flat.elements[source[0]]
        out.append({"label": label, "signal": index[source], "unit": element.output_units.get(source[1], "1")})
    return out


def _nodes(flat):
    """Joined terminals of the elements, without the connectors of subsystems."""
    for path, element in flat.elements.items():
        if element.type == "connector":
            parent, _, name = path.rpartition("/")
            flat.join((path, "t"), (parent, name))
    members = {}
    for end in sorted(flat.group):
        members.setdefault(flat.find(end), []).append(end)
    names = {}
    for end, name in sorted(flat.node_names.items(), key=lambda item: (item[1].count("/"), item[1])):
        names.setdefault(flat.find(end), name)   # the outermost name wins
    out = []
    for root, ends in sorted(members.items()):
        real = [e for e in ends if e[0] in flat.elements and flat.elements[e[0]].type != "connector"]
        if not real:
            continue
        kinds = {flat.elements[p].terminals[t] for p, t in real}
        if len(kinds) > 1:
            raise CircuitError("PORT_KIND", f"A node joins terminals of different kinds: {', '.join(sorted(kinds))}", names.get(root, root[0]), "terminals", "nodes")
        out.append({"id": names.get(root, f"{real[0][0]}.{real[0][1]}"), "kind": kinds.pop(), "terminals": [list(e) for e in real]})
    return out


def build(ir):
    """Fresh blocks of a compiled model, in the order of ir['blocks']."""
    if ir.get("ir_version") != IR_VERSION:
        raise CircuitError("IR_VERSION", f"Supported version of the compiled form: {IR_VERSION}", str(ir.get("model_id", "$")), "ir_version", "model")
    out = []
    for item in ir["blocks"]:
        block = lookup(item["type"], item["path"])(item["path"], {k: decode(v) for k, v in item["parameters"].items()})
        block.setup([ir["signals"][i]["width"] for i in item["inputs"]])
        block.ins, block.outs = tuple(item["inputs"]), tuple(item["outputs"])
        block.rate = (Fraction(item["sample"]["period"]), Fraction(item["sample"]["offset"])) if item["sample"] else None
        block.guard_paths = tuple(item.get("guards", ()))
        out.append(block)
    return out


def make_part(item):
    return lookup(item["type"], item["path"])(item["path"], {k: decode(v) for k, v in item["parameters"].items()})


__all__ = ["Element", "ModelFault", "build", "compile_model", "describe", "make_part"]
