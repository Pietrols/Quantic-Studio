"""Short-circuit command and result contracts (CC-12)."""
from qe_core.validation import diagnostic, validate


def validate_shortcircuit_command(command, network=None):
    """Schema first, then the named terminals against the network."""
    errors = validate(command, "studies/short-circuit-command")
    if errors or network is None:
        return errors
    known = {row["id"] for row in network["terminals"]}
    return [diagnostic("UNKNOWN_TERMINAL", f"Unknown terminal {name}", "shortcircuit", command["id"], "terminal_ids")
            for name in command["terminal_ids"] or [] if name not in known]


def validate_shortcircuit_result(result):
    return validate(result, "studies/short-circuit-result")
