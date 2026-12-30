"""Local typed preview, deliberately not a power-network command."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from .resources import Record, digest


class InjectionPreview(Record):
    status: Literal["preview_only"] = "preview_only"
    contract: Literal["solar-injection-preview-v1"] = "solar-injection-preview-v1"
    run_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    terminal: str = Field(min_length=1, max_length=128)
    network_revision: str = Field(min_length=1, max_length=256)
    meter: str
    interval_index: int = Field(ge=0)
    start: datetime
    end: datetime
    basis: Literal["mean net injection, positive export"] = (
        "mean net injection, positive export"
    )
    representation: Literal["net_meter_injection"] = "net_meter_injection"
    power_unit: Literal["MW"] = "MW"
    p_mw: FiniteFloat
    q_mvar: None = None
    grid_available: Literal[True] = True
    network_verified: Literal[False] = False
    warning: str = (
        "Reactive control and network validation required. No power study executed. "
        "Do not combine this net injection with a second copy of the meter load."
    )

    @model_validator(mode="after")
    def check(self):
        for value in (self.terminal, self.network_revision):
            if value != value.strip() or not value or any(ord(c) < 32 for c in value):
                raise ValueError("Enter a nonblank terminal and network revision label")
        if (
            self.start.tzinfo is None
            or self.end.tzinfo is None
            or self.start.utcoffset() != UTC.utcoffset(None)
            or self.end.utcoffset() != UTC.utcoffset(None)
            or self.end <= self.start
        ):
            raise ValueError("Preview requires a positive UTC interval")
        return self

    def payload(self):
        data = self.model_dump(mode="json")
        data["duration_hours"] = (self.end - self.start).total_seconds() / 3600
        return data | {"preview_id": digest(data)}
