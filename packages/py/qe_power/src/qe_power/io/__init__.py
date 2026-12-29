"""Import of networks from other programs (WP-3.41)."""
from pathlib import PurePath

from .build import LARGEST, ImportProblem, refuse
from .matpower import read_matpower
from .psse import read_psse

READERS = {".m": read_matpower, ".raw": read_psse}


def import_network(filename, text, frequency_hz=50):
    """Outcome with a network v1 and a report of what was assumed, simplified or left out. The kind follows from the file name."""
    path = PurePath(filename)
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        return refuse(f"{path.name}: only MATPOWER cases (.m) and PSS/E raw data (.raw) can be imported")
    if len(text) > LARGEST:
        return refuse(f"{path.name} is larger than {LARGEST // 1_000_000} MB")
    try:
        return reader(text, path.stem or "imported", frequency_hz)
    except ImportProblem as problem:
        return refuse(f"{path.name}: {problem}")


__all__ = ["READERS", "import_network"]
