"""A power v1 project: one folder with network, diagrams and studies documents.

network.json   network v1 contract, required
diagrams.json  diagram contract, optional
studies.json   {"schema_version", "cases", "commands"}, optional; each entry follows its own contract
solar.json     solar contract, optional; weather, demand profiles and pictures lie in solar/<id>.json
automation.json automation document, optional: CC-22 model and its studies (qe_core.automation.study)
circuits.json  circuits, optional: CC-24 models with their drawings (qe_circuit.project)
results/       written by qe_core.results.ResultStore, never edited here
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from qe_circuit.project import empty_document as empty_circuits
from qe_circuit.project import validate_document as validate_circuits
from qe_core.automation import empty_document, validate_automation
from qe_core.power import LATEST, validate_network_v1
from qe_core.solar import validate_solar
from qe_core.studies import validate_study
from qe_core.studies.contingency import validate_contingency_command
from qe_core.studies.plant import SCHEMAS as PLANT_STUDIES
from qe_core.studies.plant import validate_plant_command
from qe_core.studies.shortcircuit import validate_shortcircuit_command
from qe_core.validation import diagnostic

FILES = {"network": "network.json", "diagrams": "diagrams.json", "studies": "studies.json", "solar": "solar.json", "automation": "automation.json", "circuits": "circuits.json"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
COLLECTIONS = ("terminals", "switches", "lines", "transformers_2w", "transformers_3w", "loads", "synchronous_machines",
               "asynchronous_machines", "static_generators", "external_grids", "shunts", "series_reactors", "earthing_transformers", "scenarios")


class StoreError(Exception):
    def __init__(self, status, diagnostics):
        super().__init__("; ".join(d.message for d in diagnostics))
        self.status, self.diagnostics = status, diagnostics


def fail(status, code, message, identifier="project", field="input", kind="project"):
    return StoreError(status, [diagnostic(code, message, kind, identifier, field)])


def default_command():
    """Contract defaults written out, so the user sees what a run will do."""
    return {"schema_version": "1.0.0", "id": "load-flow", "method": "ac_newton_raphson", "initialization": "flat_start",
            "tolerance_mva": 0.001, "max_iterations_inner": 25, "max_iterations_outer": 20, "consider_q_limits": True,
            "automatic_tap_adjustment": "off", "automatic_shunt_adjustment": False, "load_voltage_dependency": True,
            "distributed_slack": "none", "nr_max_voltage_step_pu": None}


def default_documents(network):
    case = {"schema_version": "1.0.0", "id": "base-case", "name": "Base case", "grid_ids": [g["id"] for g in network["grids"]],
            "scenario_id": None, "command_ids": ["load-flow"]}
    return {"diagrams": {"schema_version": "1.0.0", "diagrams": []},
            "studies": {"schema_version": "1.0.0", "cases": [case], "commands": [default_command()]}, "solar": empty_solar(), "automation": empty_document(), "circuits": empty_circuits()}


def empty_solar():
    """No place yet: the first solar plant asks for it."""
    return {"schema_version": "1.0.0", "site": {"name": "Site", "latitude_deg": 0, "longitude_deg": 0, "altitude_m": 0, "time_zone": "UTC", "albedo": [0.2] * 12, "horizon": [], "design_temperatures": {"cold_cell_c": 0, "hot_cell_c": 70}, "underlay": None},
            "modules": [], "inverters": [], "designs": [], "conditions": [], "operations": [], "studies": []}


def empty_network(name, frequency_hz):
    return {"schema_version": LATEST, "network_id": name, "base_mva": 100, "types": {},
            "grids": [{"id": "grid", "name": "Grid", "frequency_hz": frequency_hz}]} | {key: [] for key in COLLECTIONS}


def study_of(command):
    """The plant studies name themselves; each older command has one field that no other has."""
    if "study" in command:
        return command["study"] if isinstance(command["study"], str) and command["study"] in PLANT_STUDIES else "plant"
    return "contingency" if "load_flow" in command else "short_circuit" if "fault_type" in command else "load_flow"


CHECKS = {"contingency": validate_contingency_command, "short_circuit": validate_shortcircuit_command,
          "load_flow": lambda command, network: validate_study(command, "command"),
          **dict.fromkeys((*PLANT_STUDIES, "plant"), validate_plant_command)}


def validate_studies(studies, network):
    """Every case and command against its own contract, plus the links between them."""
    if not isinstance(studies, dict) or set(studies) != {"schema_version", "cases", "commands"} or studies["schema_version"] != "1.0.0" \
            or not all(isinstance(studies[k], list) and all(isinstance(row, dict) for row in studies[k]) for k in ("cases", "commands")):
        return [diagnostic("SCHEMA_INVALID", "Studies need schema_version 1.0.0 and lists of cases and commands", "studies", "studies", "$")]
    errors = []
    for command in studies["commands"]:
        errors += CHECKS[study_of(command)](command, network)
    known = {row["id"] for row in studies["commands"] if isinstance(row.get("id"), str)}
    for case in studies["cases"]:
        problems = validate_study(case, "case", network)
        errors += problems
        if not problems:
            errors += [diagnostic("UNKNOWN_COMMAND", f"Unknown command {name}", "case", case["id"], "command_ids")
                       for name in case["command_ids"] if name not in known]
    for kind in ("cases", "commands"):
        names = [row.get("id") for row in studies[kind]]
        for name in names:
            if not isinstance(name, str) or not NAME.fullmatch(name):
                errors.append(diagnostic("ID_CHARACTERS", "Use letters, digits, dot, dash and underscore", kind, str(name), "id"))
        errors += [diagnostic("DUPLICATE_ID", "ID is already in use", kind, name, "id") for name in {str(n) for n in names if names.count(n) > 1}]
    return errors


def validate_document(kind, data, network):
    if kind == "network":
        return validate_network_v1(data)
    if kind == "studies":
        return validate_studies(data, network)
    if kind == "solar":
        return validate_solar(data)
    if kind == "automation":
        return validate_automation(data)
    if kind == "circuits":
        return validate_circuits(data)
    return validate_study(data, "diagram")


class ProjectStore:
    def __init__(self, root, max_bytes):
        self.root, self.max_bytes = Path(root), max_bytes

    def names(self):
        return [p.name for p in sorted(self.root.iterdir()) if self._is_project(p)]

    def _is_project(self, path):
        file = path / FILES["network"]
        if not NAME.fullmatch(path.name) or path.is_symlink() or not file.is_file() or file.is_symlink() or file.stat().st_size > self.max_bytes:
            return False
        try:
            data = json.loads(file.read_bytes())
        except (OSError, ValueError):
            return False
        return isinstance(data, dict) and data.get("schema_version") in ("1.0.0", LATEST) and "terminals" in data

    def folder(self, name):
        path = self.root / name
        if not NAME.fullmatch(name) or not path.is_dir() or not self._is_project(path):
            raise fail(404, "PROJECT_NOT_FOUND", "No power v1 project with this name", name)
        return path

    def check_free(self, name):
        if not NAME.fullmatch(name):
            raise fail(422, "PROJECT_NAME", "Use letters, digits, dot, dash and underscore", name, "name")
        if (self.root / name).exists():
            raise fail(409, "PROJECT_EXISTS", "A folder with this name already exists", name, "name")

    def create(self, name, frequency_hz, network=None):
        self.check_free(name)
        path, text = self.root / name, self._encode(network or empty_network(name, frequency_hz))
        if len(text) > self.max_bytes:
            raise fail(413, "INPUT_LIMIT", "The network exceeds the configured size", name, "network")
        try:
            path.mkdir()
        except FileExistsError as exc:
            raise fail(409, "PROJECT_EXISTS", "A folder with this name already exists", name, "name") from exc
        self._write(path / FILES["network"], text)

    def read(self, name):
        """All documents, each with the etag of the bytes on disk ('' when not saved yet)."""
        path, documents = self.folder(name), {}
        for kind, file in FILES.items():
            target = path / file
            if target.is_symlink():
                raise fail(422, "PROJECT_PATH", "Project files must not be symlinks", name, file)
            if target.is_file():
                if target.stat().st_size > self.max_bytes:
                    raise fail(413, "INPUT_LIMIT", f"{file} exceeds the configured size", name, file)
                raw = target.read_bytes()
                try:
                    documents[kind] = {"etag": hashlib.sha256(raw).hexdigest(), "data": json.loads(raw)}
                except ValueError as exc:
                    raise fail(422, "INPUT_READ", f"{file} is not valid JSON", name, file) from exc
            else:
                documents[kind] = {"etag": "", "data": default_documents(documents["network"]["data"])[kind]}
        return documents

    def save(self, name, kind, etag, data):
        """Validated, atomic replacement. The caller holds the save lock."""
        if kind not in FILES:
            raise fail(404, "UNKNOWN_DOCUMENT", "Documents are network, diagrams, studies, solar, automation and circuits", name, kind)
        documents = self.read(name)
        if documents[kind]["etag"] != etag:
            raise fail(409, "EDIT_CONFLICT", f"{FILES[kind]} changed on disk since it was opened", name, "etag")
        network = data if kind == "network" else documents["network"]["data"]
        # A model with warnings can be saved; the check and the run show them.
        problems = [d for d in validate_document(kind, data, network) if kind != "automation" or d.severity == "error"]
        if problems:
            raise StoreError(422, problems)
        content = self._encode(data)
        if len(content) > self.max_bytes:
            raise fail(413, "INPUT_LIMIT", "Document exceeds the configured size", name, kind)
        self._write(self.folder(name) / FILES[kind], content)
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _encode(data):
        return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()

    @staticmethod
    def _write(target, content):
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
