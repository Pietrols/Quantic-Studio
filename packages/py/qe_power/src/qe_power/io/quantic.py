"""Quantic's own network files: version 0.2 is converted, version 1 is taken as it is (WP-3.6, WP-3.61)."""
import json

from qe_core.migrate import network_v02_to_v1
from qe_core.power import validate_network_v1
from qe_core.validation import Diagnostic, Outcome, diagnostic, validate

from .build import ImportProblem


def read_quantic(text, name, frequency_hz=50):
    try:
        network = json.loads(text)
    except ValueError as problem:
        raise ImportProblem(f"not a JSON file: {problem}") from None
    if not isinstance(network, dict):
        raise ImportProblem("a network is one JSON object")
    notes = []
    if "buses" in network:
        problems = validate(network, "power/network")
        if not problems:
            network, report = network_v02_to_v1(network, frequency_hz=frequency_hz)
            problems = [d for d in report if d.severity == "error"]
            file = {"element_type": "file", "element_id": "file", "field": "frequency_hz"}
            notes = [Diagnostic("ASSUMED", f"Version 0.2 stores no frequency; {frequency_hz} Hz is used", file, "warning"), *(d for d in report if d.severity != "error")]
    elif "terminals" in network:
        problems = validate_network_v1(network)
    else:
        raise ImportProblem("neither a network of version 0.2 (buses) nor of version 1 (terminals)")
    if problems:
        return Outcome(diagnostics=[diagnostic("IMPORT_FAILED", "The file is not a valid network", "file", "file", "content"), *problems[:20]])
    return Outcome(value=network, diagnostics=notes)
