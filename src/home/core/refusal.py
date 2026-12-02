from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Refused:
    reason: str
