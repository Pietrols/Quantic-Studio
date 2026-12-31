"""Named values of a model. A value may use other names; the order of definition does not matter.

A name with a unit holds its value in SI base units: L = 5 with unit mH is 0.005 wherever it is used. Every field of a block is in
SI as well, so L fits the field of an inductor directly. When a field holds only a name, the unit of that name must fit the field.
"""
from __future__ import annotations

import numpy as np
import pint
from qe_core.simulation import to_unit
from qe_core.units import _REGISTRY

from qe_circuit.errors import CircuitError

from .evaluate import FUNCTIONS, LanguageError, evaluate, is_matrix, simplify
from .parser import parse_expression


def base_factor(value, unit):
    """`value` in `unit`, expressed in SI base units."""
    return simplify(_REGISTRY.Quantity(value, unit).to_base_units().magnitude)


def declared_unit(parameter):
    """Unit of a named value: its own, or the one beside the number, as in {"value": 500, "unit": "ms"}."""
    value = parameter["value"]
    return parameter.get("unit") or (value.get("unit") if isinstance(value, dict) else None)


class Workspace:
    def __init__(self, parameters=(), parent=None, owner="model"):
        self.parent, self.owner = parent, owner
        self.definitions = {p["name"]: p for p in parameters}
        self.values, self._open = {}, []

    def child(self, parameters, owner):
        return Workspace(parameters, self, owner)

    def unit(self, name):
        if name in self.definitions:
            return declared_unit(self.definitions[name])
        return self.parent.unit(name) if self.parent else None

    def __call__(self, name):
        if name in self.values:
            return self.values[name]
        if name not in self.definitions:
            if self.parent is None:
                raise KeyError(name)
            return self.parent(name)
        if name in self._open:
            raise CircuitError("CIRCULAR_PARAMETER", "Parameters depend on each other: " + " > ".join([*self._open, name]), self.owner, name, "parameters")
        self._open.append(name)
        try:
            item = self.definitions[name]
            # A value given by the parent system was computed there.
            if "computed" in item:
                value = item["value"]
            else:
                value, unit = self.compute(item["value"], self.owner, name, "parameters"), item["value"].get("unit") if isinstance(item["value"], dict) else None
                if unit and item.get("unit"):       # both: the two must measure the same thing
                    try:
                        to_unit(1.0, unit, item["unit"])
                    except (ValueError, pint.errors.PintError, AttributeError) as exc:
                        raise CircuitError("UNIT_MISMATCH", str(exc), self.owner, name, "parameters") from exc
                if unit or item.get("unit"):
                    value = base_factor(value, unit or item["unit"])
        finally:
            self._open.pop()
        self.values[name] = value
        return value

    def compute(self, value, element, field, kind="elements"):
        """Value of a number, text expression, list or {value, unit}, before any unit is applied."""
        try:
            if isinstance(value, dict):
                return self.compute(value["value"], element, field, kind)
            if isinstance(value, list):
                rows = [[self.compute(c, element, field, kind) for c in row] if isinstance(row, list) else self.compute(row, element, field, kind) for row in value]
                array = np.array(rows, dtype=complex if any(isinstance(c, complex) for r in rows for c in (r if isinstance(r, list) else [r])) else float)
                return simplify(array.reshape(1, -1) if array.ndim == 1 else array)
            if isinstance(value, str):
                return evaluate(parse_expression(value), self, FUNCTIONS)
            return simplify(value)
        except LanguageError as exc:
            raise CircuitError(exc.code, f"{value!r}: {exc.message}", element, field, kind) from exc
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            if isinstance(exc, CircuitError):
                raise
            shown = repr(value) if not isinstance(value, int) or abs(value) < 10**30 else "The number"
            raise CircuitError("LANGUAGE", f"{shown[:200]}: {exc}", element, field, kind) from exc

    def field(self, value, unit, element, name):
        """Value of a block field in the unit of the field. A field with unit 1 takes any quantity, in SI: a gain has many units."""
        result = self.compute(value, element, name)
        given = value.get("unit") if isinstance(value, dict) else None
        try:
            if given:
                return base_factor(result, given) if unit == "1" else simplify(to_unit(result, given, unit))
            if unit != "1" and isinstance(value, str) and value.strip().isidentifier() and self.unit(value.strip()):
                to_unit(1.0, str(_REGISTRY.Quantity(1.0, self.unit(value.strip())).to_base_units().units), unit)
        except (ValueError, pint.errors.PintError, AttributeError) as exc:
            raise CircuitError("UNIT_MISMATCH", str(exc), element, name) from exc
        return result


__all__ = ["Workspace", "is_matrix"]
