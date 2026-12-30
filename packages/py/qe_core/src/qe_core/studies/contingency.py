"""Contingency command and result contracts (CC-8, WP-3.14)."""
from qe_core.validation import diagnostic, validate

OUTAGE_KINDS = ("lines", "transformers_2w", "transformers_3w", "series_reactors", "synchronous_machines",
                "static_generators", "external_grids", "loads", "shunts", "asynchronous_machines", "terminals")
MONITORED_KINDS = ("lines", "transformers_2w", "transformers_3w", "series_reactors", "terminals")


def validate_contingency_command(command, network=None):
    """Schema first, then every referenced id against the network."""
    errors = validate(command, "studies/contingency-command")
    if errors:
        return errors

    def issue(code, field, message):
        errors.append(diagnostic(code, message, "contingency", command["id"], field))

    limits = command["limits"]
    if limits["v_min_pu"] >= limits["v_max_pu"]:
        issue("VOLTAGE_LIMITS", "limits.v_min_pu", "Minimum voltage must lie below the maximum")
    if not command["n_minus_1"] and not command["groups"]:
        issue("NO_CONTINGENCIES", "n_minus_1", "Name at least one outage class or group")
    names = [group["id"] for group in command["groups"]]
    for name in sorted({name for name in names if names.count(name) > 1}):
        issue("DUPLICATE_GROUP", f"groups.{name}", "Group id must be unique")
    if network is not None:
        known = {row["id"] for kind in OUTAGE_KINDS for row in network[kind]}
        for group in command["groups"]:
            for identifier in group["element_ids"]:
                if identifier not in known:
                    issue("UNKNOWN_OUTAGE", f"groups.{group['id']}.element_ids", f"Unknown element {identifier}")
        visible = {row["id"] for kind in MONITORED_KINDS for row in network[kind]}
        for identifier in command.get("monitored_element_ids") or []:
            if identifier not in visible:
                issue("UNKNOWN_MONITORED", "monitored_element_ids", f"Unknown branch or terminal {identifier}")
    return errors


def validate_contingency_result(result):
    return validate(result, "studies/contingency-result")
