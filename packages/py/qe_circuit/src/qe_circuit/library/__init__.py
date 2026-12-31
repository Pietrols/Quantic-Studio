"""The element catalogue. Importing a module registers its elements."""
from qe_circuit.circuit import coupling, devices, machines, parts, switches  # noqa: F401
from qe_circuit.digital import library as logic  # noqa: F401
from qe_circuit.digital import pins, virtual  # noqa: F401
from qe_circuit.digital.avr import part  # noqa: F401

from . import continuous, discrete, events, functions, modulation, ports, sources  # noqa: F401
