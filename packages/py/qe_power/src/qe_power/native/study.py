"""Common frame of the plant studies: validate, prepare the network, and build the shared result (CC-9)."""
from importlib import import_module

from numpy.linalg import LinAlgError
from qe_core.power import apply_scenario
from qe_core.studies.plant import validate_plant_command

from qe_power.native.core import compile_model
from qe_power.native.core.equipment import with_tolerance
from qe_power.native.loadflow.register import provenance

# Loaded by name when a study runs, because every engine imports this module.
ENGINES = {
    "motor_starting": ("motor", "motor_starting_study"), "harmonic": ("harmonic", "harmonic_study"), "protection": ("protection", "protection_study"),
    "arc_flash": ("protection.arcflash", "arc_flash_study"), "ansi_duty": ("ansi", "ansi_study"), "voltage_stability": ("stability", "voltage_stability_study"),
    "unbalanced_load_flow": ("unbalanced", "unbalanced_study"), "transient_stability": ("dynamics", "transient_stability_study"), "optimal_power_flow": ("opf", "optimal_power_flow_study"),
    "capacitor_placement": ("planning.capacitors", "capacitor_study"), "battery_sizing": ("planning.battery", "battery_study"),
}

FAULTS = ("protection", "arc_flash", "ansi_duty")


class StudyError(ValueError):
    """The study cannot be done; carries diagnostics, or a plain message for the command itself."""

    def __init__(self, message="", diagnostics=()):
        super().__init__(message)
        self.diagnostics = list(diagnostics)


def column(label, unit="", digits=3):
    return {"label": label, "unit": unit, "digits": digits}


def table(title, columns, rows, note=""):
    """rows: (element id or None, cells)."""
    return {"title": title, "note": note, "columns": columns, "rows": [{"element_id": element, "cells": [_plain(c) for c in cells]} for element, cells in rows]}


def axis(label, unit="", log=False):
    return {"label": label, "unit": unit, "log": log}


def chart(title, x, y, series):
    """series: (name, x values, y values)."""
    return {"title": title, "x": x, "y": y, "series": [{"name": n, "x": [float(v) for v in xs], "y": [float(v) for v in ys]} for n, xs, ys in series]}


def fact(label, value, unit="", digits=3):
    return {"label": label, "value": _plain(value), "unit": unit, "digits": digits}


def _plain(value):
    return value if value is None or isinstance(value, str) else float(value)


def prepared(model, grid_ids):
    outcome = compile_model(model, grid_ids)
    if outcome.value is None:
        raise StudyError(diagnostics=outcome.diagnostics)
    return outcome.value, list(outcome.diagnostics)


def run_plant_study(network, command, scenario_id=None, grid_ids=None, progress=None):
    """(result, diagnostics). The result is None when the study cannot be done."""
    from qe_core.validation import diagnostic

    problems = validate_plant_command(command, network if isinstance(network, dict) and "terminals" in network else None)
    if problems:
        return None, problems
    model, problems = apply_scenario(network, scenario_id)
    if problems:
        return None, problems
    # Studies of the largest fault current take the smallest impedance, all others the largest.
    model = with_tolerance(model, -1 if command["study"] in FAULTS and command.get("case", "max") == "max" else 1)
    module, name = ENGINES[command["study"]]
    study = getattr(import_module(f"qe_power.native.{module}"), name)
    try:
        found, notes = study(model, command, grid_ids, progress or (lambda *_: None))
    except StudyError as exc:
        return None, exc.diagnostics or [diagnostic("STUDY_REFUSED", str(exc), command["study"], command["id"], "command")]
    except (LinAlgError, RuntimeError) as exc:
        if "singular" not in str(exc).lower():
            raise
        return None, [diagnostic("SINGULAR_NETWORK", f"The equations of this network have no unique solution ({exc}). Check for impedances that are zero or cancel each other", command["study"], command["id"], "command")]
    empty = {"status": "completed", "summary": [], "tables": [], "charts": [], "limits_checked": False, "violations": [], "working": [], "assumptions": [], "messages": []}
    return {"schema_version": "1.0.0", "study": command["study"], "network_id": model["network_id"], "command_id": command["id"], "scenario_id": scenario_id,
            **empty, **found, "provenance": provenance(network, command, scenario_id, grid_ids)}, notes
