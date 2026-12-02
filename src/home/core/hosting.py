from dataclasses import dataclass
from enum import Enum

lazy from ordered import FrozenList

from home.core.backend.kinds import Capability


class Source(Enum):
    STATUSES = "statuses"
    CHECKS = "checks"
    WORKFLOWS = "workflows"


class State(Enum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class Request:
    revision: str
    source: Source


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    state: State


@dataclass(frozen=True, slots=True)
class Report:
    revision: str
    source: Source
    checks: FrozenList[Check]


def capability(source: Source) -> Capability:
    match source:
        case Source.STATUSES:
            return Capability.READ_STATUSES
        case Source.CHECKS:
            return Capability.READ_CHECKS
        case Source.WORKFLOWS:
            return Capability.READ_WORKFLOWS
