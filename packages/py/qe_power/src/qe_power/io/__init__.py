"""Import of networks from other programs (WP-3.41, WP-3.45)."""
from pathlib import PurePath

from .build import LARGEST, ImportProblem, refuse
from .dgs import read_dgs
from .matpower import read_matpower
from .psse import read_psse
from .quantic import read_quantic

READERS = {".m": read_matpower, ".raw": read_psse, ".dgs": read_dgs, ".json": read_quantic}


def import_network(filename, text, frequency_hz=50):
    """Outcome with a network v1 and a report of what was assumed, simplified or left out. The kind follows from the file name."""
    path = PurePath(filename)
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        return refuse(f"{path.name}: only MATPOWER cases (.m), PSS/E raw data (.raw), PowerFactory DGS text files (.dgs) and Quantic networks (.json) can be imported")
    if len(text) > LARGEST:
        return refuse(f"{path.name} is larger than {LARGEST // 1_000_000} MB")
    try:
        return reader(text, path.stem or "imported", frequency_hz)
    except ImportProblem as problem:
        return refuse(f"{path.name}: {problem}")
    except ArithmeticError as problem:
        return refuse(f"{path.name}: the file holds numbers that no network can have ({problem.args[-1] if problem.args else type(problem).__name__})")


__all__ = ["READERS", "import_network"]
