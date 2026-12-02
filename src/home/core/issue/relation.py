from dataclasses import dataclass
from typing import override

lazy from ordered import FrozenList

from home.core.issue.tracking import ReadFailure
lazy from home.core.issue_ids import IssueKey


@dataclass(frozen=True, slots=True)
class RelationChange:
    relation: str
    targets: FrozenList[IssueKey]


@dataclass(frozen=True, slots=True)
class RelationStep:
    effect: str
    request: str


@dataclass(frozen=True, slots=True)
class Unheld:
    reason: str

    @override
    def __str__(self) -> str:
        return f"the tracker cannot hold the relation: {self.reason}"


type Unrelatable = ReadFailure | Unheld
