"""Ports of subsystems, and sinks."""
from qe_circuit.base import Block, Element, P, register


@register
class Subsystem(Element):
    """Opened up by the compiler; listed here so that the catalogue is complete."""
    type, title = "subsystem", "Subsystem"


@register
class Inport(Block):
    type, title = "inport", "Input of a subsystem"
    inputs = ()


@register
class Outport(Block):
    type, title = "outport", "Output of a subsystem"
    outputs = ()


@register
class Connector(Element):
    type, title = "connector", "Terminal of a subsystem"
    P = {"kind": P("electrical", kind="choice", choices=("electrical", "rotational", "digital"))}

    @classmethod
    def ports(cls, p):
        return (), (), {"t": p["kind"]}


@register
class Scope(Block):
    type, title = "scope", "Scope"
    outputs = ()
    direct = frozenset()
    P = {"label": P("", kind="text", help="Name on the plot; empty is the name of the scope")}

    def out(self, t, x, d, u):
        return ()


@register
class Terminator(Scope):
    type, title = "terminator", "End of an unused signal"
    P = {}


@register
class Enable(Block):
    """Makes its subsystem conditional: it runs while the signal is above zero. The mode is (sign of the signal, running)."""
    type, title, equation = "enable", "Enable port of a subsystem", "the subsystem runs while u > 0"
    outputs = ()
    direct = frozenset()
    P = {"states": P("hold", kind="choice", choices=("hold", "reset"), help="States when the subsystem starts again")}
    d0 = (False, False)

    def out(self, t, x, d, u):
        return ()

    def crossings(self, t, x, d, u):
        return (u[0],)

    def sync(self, t, x, d, u):
        on = bool(u[0] > 0)
        return None if on == d[1] else (x, (on, on))


@register
class Trigger(Enable):
    """Runs its subsystem once at each edge. The mode is (sign of the signal, fires now)."""
    type, title, equation = "trigger", "Trigger port of a subsystem", "the subsystem runs once at each edge of u"
    P = {"edge": P("rising", kind="choice", choices=("rising", "falling", "either"))}
    d0 = (None, False)

    def sync(self, t, x, d, u):
        high = bool(u[0] > 0)
        if high == d[0]:
            return None
        fires = d[0] is not None and {"rising": high, "falling": not high, "either": True}[self.p["edge"]]
        return x, (high, fires or d[1])
