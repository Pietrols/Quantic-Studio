"""Lets `uv run pytest` from the repository root find this preview, which is not an installed package yet."""

import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
