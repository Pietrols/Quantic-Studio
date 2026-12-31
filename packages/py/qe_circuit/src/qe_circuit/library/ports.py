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
