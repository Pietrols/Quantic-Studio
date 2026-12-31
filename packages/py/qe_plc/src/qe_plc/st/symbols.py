"""What an editor can offer for a language: its words, the inputs and outputs of its blocks, and the arguments of its functions."""
from __future__ import annotations

from qe_core.automation import load_profile

from .. import values as T
from ..ir.model import LIBRARIES
from ..library.functions import PARAMETERS
from ..parser import BLOCKS
from .build import LANGUAGE
from .lexer import KEYWORDS

SUBSET_WORDS = ("IF", "THEN", "ELSIF", "ELSE", "END_IF", "AND", "OR", "XOR", "NOT", "MOD", "TRUE", "FALSE")
BODY_ONLY = {w for w in KEYWORDS if not w.startswith(("VAR", "END_VAR", "PROGRAM", "END_PROGRAM", "FUNCTION", "END_FUNCTION", "TYPE", "END_TYPE", "STRUCT", "END_STRUCT"))} - {
    "ARRAY", "CONSTANT", "RETAIN"}


def symbols(profile_id: str, version: str) -> dict:
    """The words are those that can stand in a body; declarations are fields of a table here, not text."""
    profile = load_profile(profile_id, version)
    full, library = profile_id == LANGUAGE, profile["library"]
    blocks = LIBRARIES[library["library_id"]][0] if library["library_id"] in LIBRARIES else BLOCKS
    plain = [t for t in profile["types"] if t != "STRING"]
    return {"words": sorted(BODY_ONLY if full else SUBSET_WORDS),
            "blocks": {name: {"inputs": dict(blocks[name][0]), "outputs": dict(blocks[name][1])} for name in library["blocks"]},
            "functions": {name: list(PARAMETERS[name]) for name in library["functions"]},
            "conversions": [f"{a}_TO_{b}" for a in plain for b in plain if T.converts(a, b)] if full else []}
