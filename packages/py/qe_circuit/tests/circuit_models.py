"""Short notation for models in tests: elements as (id, type, fields), lines as 'a.port' -> 'b.port c.port'."""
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
