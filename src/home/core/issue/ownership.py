from dataclasses import dataclass
from typing import override

lazy from ordered import FrozenList

from home.core.refusal import Refused
lazy from home.core.issue_ids import IssueId


@dataclass(frozen=True, order=True, slots=True)
class Repository:
    text: str

    @override
    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True)
class Owner:
    repository: Repository
    issue: IssueId
    branch: str


@dataclass(frozen=True, slots=True)
class Record:
    owner: Owner


@dataclass(frozen=True, slots=True)
class Existing:
    owner: Owner


type Reservation = Record | Existing


@dataclass(frozen=True, slots=True)
class OtherOwner:
    owner: Owner


@dataclass(frozen=True, slots=True)
class UnrecordedBranch:
    pass


@dataclass(frozen=True, slots=True)
class MultipleBranches:
    pass


type Conflict = OtherOwner | UnrecordedBranch | MultipleBranches


def reserve(
    repository: Repository,
    issue: IssueId,
    branch: str,
    recorded: FrozenList[Owner],
    *,
    exists: bool,
) -> Reservation | Conflict:
    owned = FrozenList(
        owner
        for owner in recorded
        if owner.repository == repository and owner.issue == issue
    )
    if len(owned) > 1:
        return MultipleBranches()
    first = next(iter(owned), None)
    chosen = first.branch if first is not None else branch
    other = next(
        (
            owner
            for owner in recorded
            if owner.repository == repository
            and owner.branch == chosen
            and owner.issue != issue
        ),
        None,
    )
    if other is not None:
        return OtherOwner(other)
    if first is not None:
        return Existing(first)
    if exists:
        return UnrecordedBranch()
    return Record(Owner(repository, issue, branch))


def requested(reservation: Reservation, branch: str) -> Refused | None:
    owned = reservation.owner.branch
    if owned == branch:
        return None
    return Refused(
        f"this issue owns {owned}; its branch cannot be renamed by a refreshed issue"
    )
