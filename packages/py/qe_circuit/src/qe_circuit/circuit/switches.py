"""Ideal switches (WP-6.30): a part is in one of a few modes, and each mode has linear equations.

    closed:  v = Vf + Ron i          open:  i = Goff v

The solver steps with fixed modes, finds the instant at which a mode ends, goes there, and chooses the modes that fit after it with
the charges of capacitors and the fluxes of coils unchanged. Nothing is smoothed, so an edge costs one new start and no tiny steps.
"""
from __future__ import annotations

from qe_circuit.base import P, register, show

from .parts import TwoTerminal

ON = {"on_resistance": P(1e-3, "ohm", low=0), "off_conductance": P(1e-9, "siemens", above=0, help="Leakage; it settles how a blocked voltage divides")}
ENERGY = {"on_energy": P([], kind="matrix", help="Rows [current, energy in J] for switching on at the reference voltage. Left out: unknown, and the losses say so; [[0, 0]]: none"),
          "off_energy": P([], kind="matrix", help="The same for switching off"),
          "reference_voltage": P(1.0, "volt", above=0, help="Voltage at which the energies were measured; they follow the voltage in proportion"),
          "resistance_rise": P(0.0, "1/kelvin", help="Rise of the on resistance per kelvin above 25 degrees Celsius, as a share")}
OFF, CLOSED, DIODE = 0, 1, 2
OPEN_CONTACT = OFF


class Switching(TwoTerminal):
    """`i` flows from p to n. `modes` names the modes; mode 0 is open."""
    branches = ("i",)
    conducts = (("p", "n"),)
    modes = ("open", "closed")
    forward = 0.0

    def stamp(self, m):
        m.inject("p", "i", 1.0)
        m.inject("n", "i", -1.0)

    def sense(self, m):
        pass

    def drop(self, mode):
        """(voltage, resistance, sign of the current direction) of a closed mode."""
        return self.p.get("forward_voltage", 0.0), self.p["on_resistance"], 1.0

    def stamp_mode(self, m, mode):
        if mode == OFF:
            m.row("i", "i", -1.0)
            m.row("i", "p", self.p["off_conductance"])
            m.row("i", "n", -self.p["off_conductance"])
            return
        v, r, sign = self.drop(mode)
        m.row("i", "p", 1.0)
        m.row("i", "n", -1.0)
        m.row("i", "i", -r)
        if v:
            m.constant("i", -sign * v)

    def joins(self, mode):
        return (("p", "n"),) if mode != OFF else ()

    def carries(self, mode):
        """1 or -1 for a mode that carries current in one direction only, 0 for both."""
        return 1

    def current(self, now):
        return now.x("i")

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        """The mode that the part itself wants with this gate, voltage and current."""
        raise NotImplementedError

    def edge(self, mode, v, i):
        """A value that is positive while the mode lasts and turns negative where it ends; None without such an end."""
        return None

    timed_mode = None        # timed_mode(t) -> mode, for a contact that a clock moves and nothing else

    def explain(self, now):
        k = now.system.switching.index(self)
        mode = now.system.mode[k]
        if mode == OFF:
            return "open: i = Goff v", f"v = {show(now.v('p', 'n'))} V", f"i = {show(now.x('i'))} A"
        v, r, sign = self.drop(mode)
        return f"{self.modes[mode]}: v = Vf + Ron i", f"Vf = {show(sign * v)} V, Ron = {show(r)} ohm, i = {show(now.x('i'))} A", f"v = {show(now.v('p', 'n'))} V"


@register
class Switch(Switching):
    type, title, equation = "ideal_switch", "Ideal switch", "closed while the gate is above 0.5: v = Ron i, in both directions"
    fidelity = "ideal switch: it changes in no time"
    P = {**ON, **ENERGY}
    inputs = ("gate",)

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        return CLOSED if gate else OFF

    def carries(self, mode):
        return 0


@register
class IdealDiode(Switching):
    type, title, equation = "ideal_diode", "Ideal diode", "conducts while i > 0: v = Vf + Ron i; blocks while v < Vf"
    fidelity = "ideal diode: it changes in no time and without reverse recovery"
    P = {"forward_voltage": P(0.0, "volt", low=0), **ON, **ENERGY}
    modes = ("blocking", "conducting")

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        if mode == OFF:
            return CLOSED if v > self.p["forward_voltage"] + v_tol else OFF
        return OFF if i < -i_tol else CLOSED

    def edge(self, mode, v, i):
        return i if mode else self.p["forward_voltage"] - v


@register
class Thyristor(Switching):
    type, title, equation = "thyristor", "Thyristor", "starts to conduct with a gate signal and v > Vf, conducts until i falls to 0"
    fidelity = "ideal thyristor: it changes in no time and blocks again at once after its current ends (no recovery time)"
    P = {"forward_voltage": P(0.0, "volt", low=0), **ON, **ENERGY}
    modes = ("blocking", "conducting")
    inputs = ("gate",)

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        if mode == OFF:
            return CLOSED if gate and v > self.p["forward_voltage"] + v_tol else OFF
        return OFF if i < -i_tol else CLOSED

    def edge(self, mode, v, i):
        # An open thyristor waits for its gate, and with the gate on for the voltage.
        return i if mode else (self.p["forward_voltage"] - v if self.gate_on else None)

    gate_on = False


@register
class TransistorSwitch(Switching):
    type, title, equation = "transistor_switch", "Transistor with diode", "from p to n while the gate is above 0.5; from n to p through its diode"
    fidelity = "ideal transistor with an ideal diode against it: both change in no time"
    P = {"forward_voltage": P(0.0, "volt", low=0), **ON, "diode_voltage": P(0.0, "volt", low=0), "diode_resistance": P(1e-3, "ohm", low=0), **ENERGY,
         "recovery_energy": P([], kind="matrix", help="Rows [current, energy in J] for the end of conduction of the diode")}
    modes = ("open", "transistor", "diode")
    inputs = ("gate",)

    def carries(self, mode):
        return 1 if mode == CLOSED else -1

    def drop(self, mode):
        return (self.p["forward_voltage"], self.p["on_resistance"], 1.0) if mode == CLOSED else (self.p["diode_voltage"], self.p["diode_resistance"], -1.0)

    def next_mode(self, mode, gate, v, i, v_tol, i_tol):
        if mode == CLOSED:
            return CLOSED if gate and i >= -i_tol else OFF
        if mode == DIODE:
            return DIODE if i <= i_tol else OFF
        if gate and v > self.p["forward_voltage"] + v_tol:
            return CLOSED
        return DIODE if v < -self.p["diode_voltage"] - v_tol else OFF

    def edge(self, mode, v, i):
        if mode == CLOSED:
            return i
        if mode == DIODE:
            return -i
        up = self.p["forward_voltage"] - v if self.gate_on else None
        down = v + self.p["diode_voltage"]
        return down if up is None else min(up, down)

    gate_on = False
