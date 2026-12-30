import pytest


def variable(name, section, kind, **more):
    return {"id": "v-" + name, "name": name, "section": section, "type": kind, **more}


@pytest.fixture
def project():
    """A pump project with two controllers' worth of everything the contract can hold."""
    return {
        "schema_version": "1.0.0", "project_id": "pump", "name": "Pump station",
        "data_types": [
            {"id": "t-mode", "name": "Mode", "kind": "enumeration", "values": ["Off", "Auto"], "initial": "Off"},
            {"id": "t-limits", "name": "Limits", "kind": "structure", "fields": [
                {"name": "Low", "type": "REAL", "initial": 1.5, "unit": "kPa"},
                {"name": "History", "type": {"array": [{"low": 1, "high": 3}], "of": "INT"}, "initial": [1, 2, 3]}]},
            {"id": "t-level", "name": "Level", "kind": "alias", "type": "REAL"},
        ],
        "program_units": [
            {"id": "p-main", "name": "Main", "kind": "program", "body": {"language": "st", "text": "Run := Start;"}, "variables": [
                variable("Start", "input", "BOOL"), variable("Run", "output", "BOOL"),
                variable("Height", "input", "Level", unit="m"), variable("Delay", "internal", "TON"),
                variable("Set", "internal", "Limits", initial={"Low": 2.0}), variable("Big", "internal", "ULINT", initial="18446744073709551615"),
                variable("Text", "internal", {"string_length": 5}, initial="hello")]},
        ],
        "controllers": [{
            "id": "c1", "name": "PLC 1", "profile": {"profile_id": "wide", "version": "1.0.0"},
            "resources": [{
                "id": "r1", "name": "CPU", "tags": [
                    {"id": "tag-start", "name": "StartPB", "type": "BOOL"}, {"id": "tag-run", "name": "PumpRun", "type": "BOOL"},
                    {"id": "tag-level", "name": "TankLevel", "type": "REAL", "unit": "m"}],
                "tasks": [{"id": "k1", "name": "Fast", "kind": "cyclic", "period_ms": 20, "priority": 1},
                          {"id": "k2", "name": "Stop", "kind": "event", "trigger_tag_id": "tag-start", "priority": 0}],
                "program_instances": [{"id": "i1", "name": "Main_1", "unit_id": "p-main", "task_id": "k1", "connections": [
                    {"variable_id": "v-Start", "tag_id": "tag-start"}, {"variable_id": "v-Run", "tag_id": "tag-run"},
                    {"variable_id": "v-Height", "tag_id": "tag-level"}]}]}],
            "io_modules": [{"id": "m1", "name": "Slot 1", "channels": [
                {"id": "ch1", "name": "DI0", "direction": "input", "signal": "digital", "tag_id": "tag-start"},
                {"id": "ch2", "name": "AI0", "direction": "input", "signal": "analog", "tag_id": "tag-level"},
                {"id": "ch3", "name": "DO0", "direction": "output", "signal": "digital", "tag_id": None}]}]}],
        "devices": [{"id": "d1", "label": "Start button", "tag_ids": ["tag-start"]}],
        "processes": [],
    }


@pytest.fixture(autouse=True)
def wide_profile(monkeypatch):
    """A profile that allows every type, so contract tests do not depend on what the engine supports today."""
    from qe_core.automation import profiles
    from qe_core.automation.types import ELEMENTARY
    base = profiles.load_profile("quantic-st-0.1", "0.1.0")
    wide = {**base, "profile_id": "wide", "version": "1.0.0", "types": sorted(ELEMENTARY),
            "derived_types": ["alias", "array", "enumeration", "structure"],
            "program_unit_kinds": ["program", "function", "function_block"]}
    real = profiles._all()
    monkeypatch.setattr(profiles, "_all", lambda: {**real, ("wide", "1.0.0"): wide})
