"""Tests that read the private library. What they print must hold nothing of a book (AGENTS.md rule 6), also when they fail."""
import contextlib
import functools
import io

import pytest


class Differs(AssertionError):
    """Its text is shown: names, places in a list and sizes of errors, never a value."""


def private(test):
    """Runs a test without showing values. The traceback of pytest would print the arguments of every function, and messages of the engine hold numbers of the circuit."""
    @functools.wraps(test)
    def run(**fixtures):
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                test(**fixtures)
            return
        except Differs as exc:
            text = str(exc)
        except Exception as exc:
            text = f"stopped by {type(exc).__name__}"
        pytest.fail(text, pytrace=False)
    run.is_private = True
    return run


def near(name, found, expected, half):
    """Not further apart than `half`. Shows the size of the error in units of `half`."""
    error = abs(found - expected) / half
    if not error <= 1:
        raise Differs(f"{name}: the error is {error:.2g} times what is allowed")


def agree(found, book):
    """Every reading agrees with the print within half of its last digit."""
    for name, half in book["half"].items():
        near(name, found[name], book[name], half)
