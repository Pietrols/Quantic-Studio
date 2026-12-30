"""Capability profiles shipped with the product: what each controller language supports."""
from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=1)
def _all():
    found = {}
    for item in sorted(files(__name__).iterdir(), key=lambda p: p.name):
        if item.name.endswith(".json"):
            profile = json.loads(item.read_text(encoding="utf-8"))
            found[profile["profile_id"], profile["version"]] = profile
    return found


def available_profiles() -> list[tuple[str, str]]:
    return list(_all())


def load_profile(profile_id: str, version: str):
    """The profile, or None. The caller must not change it."""
    return _all().get((profile_id, version))
