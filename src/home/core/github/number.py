from dataclasses import dataclass
from typing import override

from ordered import FrozenList

from home.core.clock import U64_MAX
from home.core.tracker import IdKind, Issuer, Issuers, positive_number
lazy from home.core.issue_ids import IssueId

ADAPTER = "github"

ISSUER = Issuer(ADAPTER, IdKind.NUMBER)

ISSUERS = Issuers(FrozenList((ISSUER,)))


@dataclass(frozen=True, order=True, slots=True)
class IssueNumber:
    value: int

    @override
    def __str__(self) -> str:
        return str(self.value)


def issue_number(number: int) -> IssueNumber | None:
    return IssueNumber(number) if 0 < number <= U64_MAX else None


def issue_number_read(text: str) -> IssueNumber | None:
    number = positive_number(text)
    return IssueNumber(number) if number is not None else None


def tracked_number(issue: IssueId) -> IssueNumber | None:
    return issue_number_read(issue.text)
