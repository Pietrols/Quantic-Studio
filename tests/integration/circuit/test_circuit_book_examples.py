"""Worked examples of owned books, run by the engines. The data stays in the private library (AGENTS.md rule 6)."""
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tests" / "benchmarks"), str(ROOT / "packages" / "py" / "qe_circuit" / "tests")]
from circuit_models import circuit, model, simulate  # noqa: E402
from private_fixtures import load_private_fixture  # noqa: E402
from qe_circuit.circuit import studies  # noqa: E402
from qe_circuit.design import methods, tf  # noqa: E402
from qe_circuit.lang.session import Session  # noqa: E402
from qe_circuit.measure import crossing_time, step_info  # noqa: E402


def example(name):
    return load_private_fixture("circuits-control.json")[name]


def agree(found, book):
    """Names of the readings that differ from the print by more than half of its last digit. No value is shown."""
    wrong = [name for name, half in book["half"].items() if abs(found[name] - book[name]) > half]
    assert not wrong, f"differ from the print: {wrong}"


def test_servo_with_speed_feedback():
    book = example("ogata-5-2")
    rows, _ = simulate(model(
        [("r", "step", {}), ("e", "sum", {"signs": "+--"}), ("k", "gain", {"gain": "K"}), ("p", "transfer_function", {"denominator": "[J B]"}), ("i", "integrator", {}),
         ("h", "gain", {"gain": "Kh"})], [("r", "e.in1"), ("e", "k"), ("k", "p"), ("p", "i h"), ("i", "e.in2"), ("h", "e.in3")],
        parameters={n: book[n] for n in ("J", "B", "K", "Kh")}, record="i", stop_s=10, max_step_s=0.01, relative_tolerance=1e-8))
    t, y = np.array(rows).T
    info = step_info(t, y, final=1)
    agree({"overshoot": info["overshoot_percent"] / 100, "peak_time": info["peak_time_s"], "rise_time_0_to_100": crossing_time(t, y, 1.0)}, book)


def at_rest(parts, nodes, record):
    found = studies.operating_point(circuit(parts, nodes, record))
    assert found["status"] == "complete"
    return {p["label"]: p["value"] for p in found["values"]["points"]}


def test_mosfet_with_its_gate_at_its_drain():
    book = example("sedra-4-3")
    v = at_rest([("V", "voltage_source", {"dc": book["supply"]}), ("R", "resistor", {"resistance": book["R"]}), ("g", "ground", {}),
                 ("M", "mosfet", {"threshold": book["vt"], "transconductance": book["k"], "width": book["W"], "length": book["Lg"]})], ["V.p R.p", "R.n M.d M.g", "V.n M.s M.b g.t"], "R.i M.d")
    agree({"id_a": v["R.i"], "vd": v["M.d"]}, book)


def test_transistor_with_a_resistor_at_its_emitter():
    book = example("sedra-5-4")
    isat = book["ic_a"] / math.exp(book["vbe_assumed"] / 0.0258649)
    v = at_rest([("VB", "voltage_source", {"dc": book["vb"]}), ("VC", "voltage_source", {"dc": book["vcc"]}), ("RE", "resistor", {"resistance": book["re"]}), ("RC", "resistor", {"resistance": book["rc"]}),
                 ("Q", "bjt", {"forward_beta": book["beta"], "saturation_current": isat}), ("g", "ground", {})], ["VB.p Q.b", "VC.p RC.p", "RC.n Q.c", "Q.e RE.p", "VB.n VC.n RE.n g.t"], "Q.e Q.c RE.i RC.i")
    agree({"ve": v["Q.e"], "vc": v["Q.c"], "ie_a": v["RE.i"], "ic_a": v["RC.i"]}, book)


def window(text, **values):
    session = Session()
    session.variables.update({k: np.array([v], dtype=float) if isinstance(v, list) else float(v) for k, v in values.items()})
    session.run(text)
    return session.variables


def test_tuning_from_the_steepest_slope():
    book = example("astrom-4-1")
    v = window("p = pidtune(tf(1, den), 'znstep', 'PID');", den=book["den"])["p"]
    curve = methods.reaction_curve(tf([1], book["den"]))
    agree({"a": curve["a"], "L": curve["L"], **v}, book)


def test_state_feedback_for_three_poles():
    book = example("ogata-12-2")
    k = methods.place([[0, 1, 0], [0, 0, 1], book["last_row"]], [[0], [0], [1]], [complex(*p) for p in book["poles"]])["K"]
    agree(dict(zip(("k1", "k2", "k3"), k.ravel(), strict=True)), book)


def test_settings_for_a_process_with_dead_time():
    book = example("seborg-12-5")
    g = (book["gain"], book["tau"], book["theta"])
    a, b, c = methods.lambda_tuning(*g, book["tc"]).values, methods.lambda_tuning(*g, book["theta"]).values, methods.amigo(*g).values
    agree({"imc_K": a["K"], "imc_Ti": a["Ti"], "imc2_K": b["K"], "amigo_Ti": c["Ti"]}, book)


def test_ultimate_gain_of_a_process_with_dead_time():
    book = example("seborg-12-7")
    v = window("g = delayed(tf(gain, [tau 1]), theta); [ku, pu] = ultimate(g); a = pidtune(g, 'amigo', 'PI');", **{k: book[k] for k in ("gain", "tau", "theta")})
    agree({"ku": v["ku"], "pu": v["pu"], "amigo_K": v["a"]["K"]}, book)
