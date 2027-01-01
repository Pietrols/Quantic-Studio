"""Short notation for models in tests: elements as (id, type, fields), lines as 'a.port' -> 'b.port c.port'."""
import json

from qe_circuit.compile import compile_model
from qe_circuit.engine import Engine, Run


def _end(text, default):
    element, _, port = text.partition(".")
    return {"element": element, "port": port or default}


def system(elements, lines=(), nodes=(), name="main", parameters=()):
    out = {"id": name, "elements": [{"id": i, "type": t, **({"system": f.pop("system")} if "system" in f else {}), "parameters": f}
                                    for i, t, f in ((i, t, dict(f)) for i, t, f in elements)],
           "lines": [{"id": f"line{k}", "from": _end(a, "out"), "to": [_end(b, "in") for b in to.split()]} for k, (a, to) in enumerate(lines)],
           "nodes": [{"id": f"n_{k}", "kind": kind, "terminals": [_end(e, "p") for e in ends.split()]} for k, (kind, ends) in enumerate(nodes)]}
    if parameters:
        out["parameters"] = [{"name": n, "value": v} for n, v in dict(parameters).items()]
    return out


def model(elements, lines=(), *, parameters=(), systems=(), record=None, nodes=(), **solver):
    out = {"schema_version": "1.0.0", "model_id": "test", "name": "test", "root_system": "main",
           "parameters": [{"name": n, "value": v} for n, v in dict(parameters).items()],
           "systems": [system(elements, lines, nodes), *systems], "solver": {"method": "rk45", "stop_s": 1.0, **solver}}
    if record:
        out["record"] = [{"element": e["element"], "port": e["port"], "label": text} for text in record.split() for e in [_end(text, "out")]]
    return out


def circuit(parts, nodes, record=None, *, parameters=(), **solver):
    """nodes: 'a.p b.n' joins terminals. record: 'R1.v C1.p'."""
    m = model(parts, nodes=[("electrical", n) for n in nodes], parameters=parameters, **{"method": "trapezoidal", **solver})
    if record:
        m["record"] = [{"element": e.partition(".")[0], "port": e.partition(".")[2], "label": e} for e in record.split()]
    return m


def value(result, label):
    return next(p["value"] for p in result["values"]["points"] if p["label"] == label)


def simulate(m, progress=None):
    """(rows, run): rows are (t, value, value, ...) of the recorded signals."""
    ir = compile_model(m)
    engine = Engine(ir)
    slots = [r["signal"] for r in ir["record"]]
    rows = []
    run = Run(engine, ir["solver"], lambda t, y: rows.append((t, *(y[i] for i in slots))), progress)
    run.status, run.state = run.run()
    return rows, run


DAMAGE = (None, True, -1.0, 0, 1e308, float("nan"), float("inf"), 10**400, "", "x", "é\n", [], [[]], {}, {"value": None}, [1, "a"])


def places(value, path=()):
    """Every place in a document, the document itself first."""
    yield path
    for key, child in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from places(child, (*path, key))


def damaged(document):
    """(path, damage, document) with one value replaced or left out, for every place and every kind of damage."""
    for path in places(document):
        for bad in (*DAMAGE, "leave out"):
            if not path:
                if bad != "leave out":
                    yield path, bad, bad
                continue
            copy = json.loads(json.dumps(document))
            at = copy
            for key in path[:-1]:
                at = at[key]
            if bad == "leave out":
                del at[path[-1]]
            else:
                at[path[-1]] = bad
            yield path, bad, copy


def brief(limit=200):
    """A progress function that ends a run after a moment, for sweeps."""
    count = [0]

    def progress(_):
        count[0] += 1
        return count[0] < limit
    return progress


def mixed(parts, lines=(), nodes=(), record=None, shafts=(), **solver):
    """A model with both sides. nodes are electrical, shafts rotational; both are written 'a.p b.n'."""
    m = model(parts, lines, nodes=[*(("electrical", n) for n in nodes), *(("rotational", n) for n in shafts)], **{"method": "trapezoidal", **solver})
    if record:
        m["record"] = [{"element": e.partition(".")[0], "port": e.partition(".")[2], "label": e} for e in record.split()]
    return m


def run_mixed(m, start="rest", temperature=27.0):
    """(t, columns, run)"""
    from qe_circuit.circuit import studies
    b = studies.Bench(m, temperature, mixed=True)
    t, y = studies.run_rows(b, start=start)
    return t, y.T, b.run
