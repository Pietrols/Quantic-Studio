"""Front end of the language quantic-st-1.0 (docs/specs/structured-text-1.0.md)."""
from .build import build
from .project import build_project, locate

__all__ = ["build", "build_project", "locate"]
