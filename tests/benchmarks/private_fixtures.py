"""Private data stays on its authorized local host; absent data skips visibly."""
import json
import os
from pathlib import Path

import pytest


def load_private_fixture(relative):
    root = os.environ.get("QE_REFERENCES")
    if not root:
        pytest.skip("QE_REFERENCES unavailable; private fixture not executed")
    base = (Path(root) / "fixtures" / "textbook").resolve()
    file = (base / relative).resolve()
    if not file.is_relative_to(base):
        raise ValueError("Fixture must remain within private textbook root")
    if not file.is_file():
        pytest.skip("Private textbook fixture unavailable")
    return json.loads(file.read_text())
