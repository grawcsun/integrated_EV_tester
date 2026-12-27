from dataclasses import dataclass
from datetime import datetime, timezone
import math


@dataclass
class Measurement:
    name: str
    value: float
    unit: str
    lower: float
    upper: float
    timestamp: datetime

    @property
    def passed(self) -> bool:
        return (
            math.isfinite(self.value)
            and self.lower <= self.value <= self.upper
        )


@dataclass
class ElectricalReport:
    serial_number: str
    measurements: list[Measurement]

    @property
    def passed(self) -> bool:
        return (
            bool(self.measurements)
            and all(m.passed for m in self.measurements)
        )
