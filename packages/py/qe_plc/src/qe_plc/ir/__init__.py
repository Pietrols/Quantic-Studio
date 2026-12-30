"""Typed intermediate representation of PLC programs (docs/specs/automation-ir.md)."""
from ..scan import drive
from .from_subset import build_subset
from .machine import Machine
from .model import IR_VERSION, IrError, digest, load_ir


def run_ir(document, *, period_ms, duration_ms, events=(), program_id="program") -> dict:
    """Like `run_program`, for a program that is already IR."""
    return drive(lambda: Machine(document, period_ms), period_ms=period_ms, duration_ms=duration_ms, events=events,
                 program_id=program_id)


__all__ = ["IR_VERSION", "IrError", "Machine", "build_subset", "digest", "load_ir", "run_ir"]
