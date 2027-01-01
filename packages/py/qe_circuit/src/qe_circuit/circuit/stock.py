"""Part library: named parts with their values, their source and their rights.

A category is a label for people. What a part does is decided by its `type` alone. Entries without a source or without rights are
refused, so nobody later has to ask where a number came from. Models of manufacturers are loaded by the user and stay in the user's file.
"""
from __future__ import annotations

import json
from pathlib import Path

from qe_circuit.base import REGISTRY, resolve
from qe_circuit.errors import CircuitError
from qe_circuit.lang import Workspace

from .netlist import _Reader

OWN = "Quantic Studio, round values chosen here to teach with. Not the data of a real part."
BUILT_IN = [
    {"name": "Teaching diode", "category": "diodes", "type": "diode", "parameters": {"saturation_current": 1e-14, "emission": 1.0}},
    {"name": "Teaching power diode", "category": "diodes", "type": "diode", "parameters": {"saturation_current": 1e-9, "emission": 1.8, "series_resistance": 0.03, "breakdown_voltage": 600, "breakdown_current": 1e-5}},
    {"name": "Teaching Schottky diode", "category": "diodes", "type": "diode", "parameters": {"saturation_current": 1e-6, "emission": 1.05, "series_resistance": 0.02, "eg": 0.69, "xti": 2.0}},
    {"name": "Teaching Zener 5.1 V", "category": "diodes", "type": "zener", "parameters": {"voltage": 5.1, "test_current": 0.005, "dynamic_resistance": 20}},
    {"name": "Teaching NPN", "category": "transistors", "type": "bjt", "parameters": {"polarity": "npn", "saturation_current": 1e-14, "forward_beta": 200, "forward_early": 100}},
    {"name": "Teaching PNP", "category": "transistors", "type": "bjt", "parameters": {"polarity": "pnp", "saturation_current": 1e-14, "forward_beta": 200, "forward_early": 100}},
    {"name": "Teaching N-MOSFET, logic level", "category": "transistors", "type": "mosfet", "parameters": {"polarity": "n", "threshold": 1.5, "transconductance": 0.5, "modulation": 0.01}},
    {"name": "Teaching P-MOSFET, logic level", "category": "transistors", "type": "mosfet", "parameters": {"polarity": "p", "threshold": -1.5, "transconductance": 0.5, "modulation": 0.01}},
    {"name": "Teaching operational amplifier", "category": "amplifiers", "type": "opamp", "parameters": {"gain": 1e5, "bandwidth": 1e6, "slew_rate": 5e5, "low": -13.5, "high": 13.5}},
]


class Library:
    def __init__(self, entries=None):
        self.entries = {}
        for e in [{**e, "source": OWN, "rights": "own work"} for e in BUILT_IN] + list(entries or []):
            self.add(e)

    def add(self, entry):
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise CircuitError("LIBRARY", "An entry of a library needs a name", "library", "name", "library")
        for key in ("type", "source", "rights"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise CircuitError("LIBRARY", f"{name}: {key} is missing" + (". Say where the values come from and who may use them." if key != "type" else ""), name, key, "library")
        if name in self.entries:
            raise CircuitError("LIBRARY", f"{name} exists already", name, "name", "library")
        cls = REGISTRY.get(entry["type"])
        if cls is None or not cls.terminals:
            raise CircuitError("LIBRARY", f"{name}: {entry['type']!r} is not a part of circuits", name, "type", "library")
        cls(name, resolve(cls, entry, Workspace(), name))       # the values are checked once, when the entry comes in
        self.entries[name] = {"category": "own parts", "parameters": {}, **entry}

    def element(self, name, identity, **fields):
        """An element for a drawing. The name of the entry stays with it."""
        if name not in self.entries:
            raise CircuitError("LIBRARY", f"There is no part {name!r}", name, "name", "library")
        e = self.entries[name]
        return {"id": identity, "type": e["type"], "name": name, "parameters": {**e["parameters"], **fields}}

    def add_cards(self, text, source, rights, category="own parts"):
        """Takes the .model cards of a text that the user has the right to use. Returns the notes of the reader."""
        reader = _Reader("cards\n" + text, "cards")
        for line, card in reader.lines[1:]:
            if card.lower().startswith(".model"):
                reader._model(line, card, "main")
        kinds = {"d": "diode", "npn": "bjt", "pnp": "bjt", "nmos": "mosfet", "pmos": "mosfet"}
        for (_, name), (kind, values, _) in reader.models.items():
            if values is not None:
                if any(k.startswith("_") for k in values):
                    reader.note(0, f"model {name}: the gate capacitances per metre are left out; set cgs, cgd and cgb of the part")
                self.add({"name": name, "type": kinds[kind], "category": category, "parameters": {k: v for k, v in values.items() if not k.startswith("_")}, "source": source, "rights": rights})
        return reader.notes

    def save(self, path):
        """The user's own entries only; the built-in ones come with the program."""
        own = [e for n, e in self.entries.items() if n not in {b["name"] for b in BUILT_IN}]
        Path(path).write_text(json.dumps({"library": 1, "parts": own}, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path):
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
            parts = document["parts"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CircuitError("LIBRARY", f"{path} is not a library: {exc}", str(path), "$", "library") from None
        return cls(parts)
