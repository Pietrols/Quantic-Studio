"""Converters as ready subsystems (WP-6.31), each with its switches or averaged over a switching period.

    system("buck")                   with ideal switches and its own modulator: shows ripple, needs steps inside every period
    system("buck", averaged=True)    mean values only: the same terminals and parameters, thousands of times fewer steps

A subsystem is made of ordinary parts, so it can be opened, read and changed. Nothing in here is known to the solver.
"""
from __future__ import annotations

import math

from qe_circuit.errors import CircuitError

FAST = {"on_resistance": "Ron"}
RESISTANCES = {"Ron": (1e-3, "ohm")}


class Sheet:
    """Collects the parts of one subsystem. Ends are written 'part.port'."""

    def __init__(self, parameters):
        self.parameters, self.elements, self.lines, self.nodes, self.logic = parameters, [], [], [], []

    def add(self, name, element, **fields):
        self.elements.append({"id": name, "type": element, "parameters": fields})
        return name

    def ports(self, inputs="", terminals="", outputs=""):
        for n in inputs.split():
            self.add(n, "inport")
        for n in terminals.split():
            self.add(n, "connector")

        for n in outputs.split():
            self.add(n, "outport")

    def logic_ports(self, terminals):
        for n in terminals.split():
            self.add(n, "connector", kind="digital")

    def line(self, start, *ends):
        self.lines.append((start, ends))

    def node(self, ends):
        self.nodes.append(ends.split())

    def wire(self, ends):
        """A digital node."""
        self.logic.append(ends.split())

    def system(self, name):
        def end(text, port):
            a, _, b = text.partition(".")
            return {"element": a, "port": b or port}
        return {"id": name, "parameters": [{"name": n, "value": v, "unit": u} for n, (v, u) in self.parameters.items()], "elements": self.elements,
                "lines": [{"id": f"l{k}", "from": end(a, "out"), "to": [end(b, "in") for b in ends]} for k, (a, ends) in enumerate(self.lines, 1)],
                "nodes": [{"id": f"n{k}", "kind": "electrical", "terminals": [end(e, "t") for e in ends]} for k, ends in enumerate(self.nodes, 1)]
                + [{"id": f"d{k}", "kind": "digital", "terminals": [end(e, "t") for e in ends]} for k, ends in enumerate(self.logic, 1)]}


# ---- direct to direct: one switch, one diode, one coil ------------------------------------------------------------------------------------

CHOPPER = {"L": (1e-4, "henry"), "C": (1e-4, "farad"), "f": (5e4, "hertz"), **RESISTANCES, "Vf": (0.0, "volt")}
"""Nodes of the switch, the diode and the coil: s is the node between them, p the input, o the output, n the common side."""
CHOPPERS = {
    # switch    diode     coil     leg: upper, lower   share of the time at the upper end
    "buck": (("p", "s"), ("n", "s"), ("s", "o"), ("p", "n"), "duty"),
    "boost": (("s", "n"), ("s", "o"), ("p", "s"), ("o", "n"), "1 - duty"),
    "buck_boost": (("p", "s"), ("o", "s"), ("s", "n"), ("p", "o"), "duty"),
}


def chopper(kind, averaged):
    switch, diode, coil, leg, _ = CHOPPERS[kind]
    s = Sheet(dict(CHOPPER))
    s.ports("duty", "in out com")
    joined = {"p": ["in"], "o": ["out", "C.p"], "n": ["com", "C.n"], "s": []}

    def place(name, kind, ends, at, **fields):
        s.add(name, kind, **fields)
        for node, port in zip(ends, at, strict=True):
            joined[node].append(f"{name}.{port}")
    if averaged:
        place("leg", "averaged_leg", (*leg, "s"), ("p", "n", "out"), inductance="L", frequency="f")
        if kind == "boost":
            s.add("rest", "function", expression="1 - u")
            s.line("duty", "rest.u")
            s.line("rest", "leg.duty")
        else:
            s.line("duty", "leg.duty")
    else:
        s.add("pwm", "pwm", frequency="f")
        s.line("duty", "pwm.duty")
        s.line("pwm.gate", "S.gate")
        # With the diode of a real transistor: when the output swings above the input, the coil current turns and needs a way back.
        place("S", "transistor_switch", switch, ("p", "n"), **FAST, diode_resistance="Ron")
        place("D", "ideal_diode", diode, ("p", "n"), forward_voltage="Vf", **FAST)
    place("L", "inductor", coil, ("p", "n"), inductance="L")
    s.add("C", "capacitor", capacitance="C")
    for ends in joined.values():
        s.node(" ".join(ends))
    return s


# ---- bridges with transistors --------------------------------------------------------------------------------------------------------------


def legs(s, names, averaged):
    """One leg per name between `plus` and `minus`; the middle is the terminal of that name."""
    plus, minus = ["plus"], ["minus"]
    for n in names:
        if averaged:
            s.add(f"leg_{n}", "averaged_leg")
            plus.append(f"leg_{n}.p")
            minus.append(f"leg_{n}.n")
            s.node(f"{n}.t leg_{n}.out")
        else:
            s.add(f"{n}_up", "transistor_switch", **FAST, diode_resistance="Ron")
            s.add(f"{n}_low", "transistor_switch", **FAST, diode_resistance="Ron")
            plus.append(f"{n}_up.p")
            minus.append(f"{n}_low.n")
            s.node(f"{n}.t {n}_up.n {n}_low.p")
    s.node(" ".join(plus))
    s.node(" ".join(minus))


def h_bridge(kind, averaged):
    """reference from -1 to 1. Both legs have a modulator of their own, so the output takes three levels."""
    s = Sheet({"f": (1e4, "hertz"), **RESISTANCES})
    s.ports("reference", "plus minus a b")
    legs(s, "ab", averaged)
    for n, sign in (("a", "+"), ("b", "-")):
        s.add(f"duty_{n}", "function", expression=f"min(max((1 {sign} u) / 2, 0), 1)")
        s.line("reference", f"duty_{n}.u")
        if averaged:
            s.line(f"duty_{n}", f"leg_{n}.duty")
        else:
            s.add(f"pwm_{n}", "pwm", frequency="f", carrier="triangle")
            s.line(f"duty_{n}", f"pwm_{n}.duty")
            s.line(f"pwm_{n}.gate", f"{n}_up.gate")
            s.line(f"pwm_{n}.inverse", f"{n}_low.gate")
    return s


def motor_driver(kind, averaged):
    """Full bridge with logic inputs: in1 and in2 different turn the motor one way or the other, equal ones brake it, enable low lets it run free."""
    if averaged:
        raise CircuitError("CONVERTER", "The motor driver has no averaged form; its inputs are levels. Use h_bridge with a reference instead", "converter", "averaged", "converter")
    s = Sheet(dict(RESISTANCES))
    s.logic_ports("in1 in2 enable")
    s.ports("", "plus minus a b")
    legs(s, "ab", False)
    s.add("not1", "not_gate")
    s.add("not2", "not_gate")
    gates = {"a_up": "in1.t", "a_low": "not1.out", "b_up": "in2.t", "b_low": "not2.out"}          # each output follows its input, so equal ones short the motor
    feeds = {"in1.t": ["not1.in1"], "in2.t": ["not2.in1"], "not1.out": [], "not2.out": [], "enable.t": []}
    for name, source in gates.items():
        s.add(f"{name}_and", "and_gate", inputs=2)
        s.add(f"{name}_gate", "logic_to_signal", unknown=0)
        feeds[source].append(f"{name}_and.in1")
        feeds["enable.t"].append(f"{name}_and.in2")
        s.wire(f"{name}_and.out {name}_gate.d")
        s.line(f"{name}_gate.out", f"{name}.gate")
    for source, ends in feeds.items():
        s.wire(" ".join([source, *ends]))
    return s


def inverter(method):
    def make(kind, averaged):
        s = Sheet({"f": (1e4, "hertz"), **RESISTANCES})
        s.ports("ref_a ref_b ref_c", "plus minus a b c")
        legs(s, "abc", averaged)
        if averaged:
            common = "(max(max(a, b), c) + min(min(a, b), c)) / 2" if method == "space_vector" else "0"
            for n in "abc":
                s.add(f"duty_{n}", "function", inputs="a, b, c", expression=f"min(max((1 + {n} - {common}) / 2, 0), 1)")
                s.line(f"duty_{n}", f"leg_{n}.duty")
            for n in "abc":
                s.line(f"ref_{n}", *(f"duty_{m}.{n}" for m in "abc"))
        else:
            s.add("pwm", "pwm_three_phase", frequency="f", method=method)
            for n in "abc":
                s.line(f"ref_{n}", f"pwm.{n}")
                s.line(f"pwm.{n}_up", f"{n}_up.gate")
                s.line(f"pwm.{n}_low", f"{n}_low.gate")
        return s
    return make


# ---- rectifiers ----------------------------------------------------------------------------------------------------------------------------


def rectifier(phases, controlled):
    """Switched: a bridge on alternating terminals. Averaged: its mean direct voltage behind the resistance that the commutation stands for.

        one phase      Vd = 2/pi Vpeak cos(angle) - 2 w L / pi Id        Vpeak of the supply
        three phases   Vd = 3/pi Vpeak cos(angle) - 3 w L / pi Id        Vpeak between two lines
    """
    def make(kind, averaged):
        names = "ab" if phases == 1 else "abc"
        if averaged:
            s = Sheet({"Vpeak": (325.0 if phases == 1 else 565.0, "volt"), "f": (50.0, "hertz"), "Ls": (0.0, "henry"), **RESISTANCES, "Vf": (0.0, "volt"), **({"angle": (0.0, "rad")} if controlled else {})})
            s.ports("", "plus minus")
            k = 2 if phases == 1 else 3
            cos = " * cos(angle)" if controlled else ""
            s.add("mean", "constant", value=f"{k} / pi * Vpeak{cos} - 2 * Vf")
            s.add("E", "controlled_voltage")
            s.add("D", "ideal_diode", on_resistance="2 * Ron")
            s.add("overlap", "resistor", resistance=f"max({2 * k} * f * Ls, 1e-9)")     # k w L / pi = 2 k f L
            s.line("mean", "E.u")
            s.node("minus E.n")
            s.node("E.p overlap.p")
            s.node("overlap.n D.p")
            s.node("D.n plus")
            return s
        s = Sheet({**RESISTANCES, "Vf": (0.0, "volt"), **({"f": (50.0, "hertz"), "angle": (0.0, "rad"), "phase": (0.0, "rad")} if controlled else {})})
        s.ports("", " ".join([*names, "plus minus"]))
        # Natural order of a six-pulse bridge: 1 a up, 2 c down, 3 b up, 4 a down, 5 c up, 6 b down.
        order = {("a", 1): 1, ("b", 0): 1, ("b", 1): 2, ("a", 0): 2} if phases == 1 else {("a", 1): 1, ("c", 0): 2, ("b", 1): 3, ("a", 0): 4, ("c", 1): 5, ("b", 0): 6}
        plus, minus = ["plus"], ["minus"]
        if controlled:
            # The voltage between a and b is zero 60 degrees before the natural start of thyristor 1. The firing angle counts from that start.
            s.add("fire", "firing_pulses", frequency="f", angle="angle", pulses=2 if phases == 1 else 6, phase="phase" if phases == 1 else "phase - pi / 3")
            gates = {}
        for n in names:
            ends = [f"{n}.t"]
            for up in (1, 0):
                part = s.add(f"{n}_{'up' if up else 'low'}", "thyristor" if controlled else "ideal_diode", forward_voltage="Vf", **FAST)
                ends.append(f"{part}.{'p' if up else 'n'}")
                (plus if up else minus).append(f"{part}.{'n' if up else 'p'}")
                if controlled:
                    gates.setdefault(order[n, up], []).append(f"{part}.gate")
            s.node(" ".join(ends))
        if controlled:
            for k, ends in sorted(gates.items()):
                s.line(f"fire.t{k}", *ends)
        s.node(" ".join(plus))
        s.node(" ".join(minus))
        return s
    return make


KINDS = {
    "buck": (chopper, "Step-down converter"), "boost": (chopper, "Step-up converter"), "buck_boost": (chopper, "Inverting step-down and step-up converter"),
    "h_bridge": (h_bridge, "Full bridge"), "motor_driver": (motor_driver, "Full bridge for a motor, with logic inputs"),
    "inverter_sine": (inverter("sine"), "Three-phase inverter, sine modulation"),
    "inverter_space_vector": (inverter("space_vector"), "Three-phase inverter, space-vector modulation"),
    "diode_bridge": (rectifier(1, False), "Diode bridge, one phase"), "diode_bridge_three_phase": (rectifier(3, False), "Diode bridge, three phases"),
    "thyristor_bridge": (rectifier(1, True), "Thyristor bridge, one phase"), "thyristor_bridge_three_phase": (rectifier(3, True), "Thyristor bridge, three phases"),
}


def system(kind, averaged=False, name=None):
    """The definition of a subsystem, to be put into `systems` of a model. An element {"type": "subsystem", "system": name} uses it."""
    if kind not in KINDS:
        raise CircuitError("CONVERTER", f"There is no converter {str(kind)[:40]!r}; there are: {', '.join(KINDS)}", "converter", "kind", "converter")
    return KINDS[kind][0](kind, averaged).system(name or kind + ("_averaged" if averaged else ""))


# ---- formulas for a first design ---------------------------------------------------------------------------------------------------------------


def discontinuous_buck_ratio(duty, vin, inductance, frequency, current):
    """Vo / Vin of a step-down converter in the steady state, with a large capacitor. From the balance of volt-seconds and of charge."""
    ripple_limit = vin * duty * (1 - duty) / (2 * inductance * frequency)
    if current >= ripple_limit:
        return duty
    return duty ** 2 / (duty ** 2 + 2 * inductance * frequency * current / vin)


def largest_discontinuous_boost_inductance(vout, frequency, current, duty_low, duty_high):
    """Largest coil with which a step-up converter keeps to discontinuous current for all duties in the range, at the largest output current."""
    share = min(d * (1 - d) ** 2 for d in (duty_low, duty_high))    # d (1 - d)^2 has one hill, so its smallest value is at an end
    return vout * share / (2 * frequency * current)


def space_vector_reach():
    """Largest reference of space-vector modulation without clipping, as a share of half the direct voltage."""
    return 2 / math.sqrt(3)
