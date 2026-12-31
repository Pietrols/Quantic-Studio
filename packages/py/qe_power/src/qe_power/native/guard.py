"""What every study runner shares: how a limit is judged, and what happens when the numbers leave the range of a computer (WP-3.62)."""
import math
from functools import wraps

from numpy.linalg import LinAlgError
from qe_core.validation import diagnostic

# Rounding moves the last of about 16 digits. A duty equal to the rating is allowed, so it must not depend on the order of the rows.
ROUNDING = 1e-9


def above(value, limit):
    return value > limit + ROUNDING * abs(limit)


def below(value, limit):
    return value < limit - ROUNDING * abs(limit)


def _not_finite(value, path=""):
    """Where a result holds a number that no file and no screen can show, or None."""
    if isinstance(value, float):
        return None if math.isfinite(value) else path.strip(".")
    parts = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, (list, tuple)) else ()
    return next((found for key, part in parts if (found := _not_finite(part, f"{path}.{key}")) is not None), None)


def guarded(run):
    """A runner that always answers with a result or with a reason. Faults of the program itself still surface as they are."""
    @wraps(run)
    def guard(network, command, *more, **named):
        def refuse(code, text):
            return None, [diagnostic(code, text, "command", str(command.get("id", "command")) if isinstance(command, dict) else "command", "command")]
        try:
            result, notes = run(network, command, *more, **named)
        except (LinAlgError, RuntimeError) as exc:
            if "singular" in str(exc).lower():
                return refuse("SINGULAR_NETWORK", f"The equations of this network have no unique solution ({exc}). Check for impedances that are zero or cancel each other")
            if not isinstance(exc, LinAlgError):
                raise
            return refuse("NUMBER_RANGE", f"The calculation left the range of numbers ({exc}). {ADVICE}")
        except (OverflowError, ZeroDivisionError, FloatingPointError) as exc:
            return refuse("NUMBER_RANGE", f"The calculation left the range of numbers ({exc.args[-1] if exc.args else type(exc).__name__}). {ADVICE}")
        place = _not_finite(result)
        return refuse("NUMBER_RANGE", f"The result holds a value that is no number ({place}). {ADVICE}") if place is not None else (result, notes)
    return guard


ADVICE = "Look for a rating, voltage, impedance or exponent that is many times too large or too small"
