from dataclasses import dataclass
from typing import override

lazy from ordered import FrozenList

from home.core.clock import U64_MAX
from home.core.github.access import Repositories, Repository, repository_parse
from home.core.github.number import IssueNumber, issue_number
from home.core.issue_ids import IssueId, IssueKey
lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId
lazy from home.core.issue.native import NativeIssue
lazy from home.core.issue.observation import Locator


@dataclass(frozen=True, slots=True)
class Here:
    number: int

    @override
    def __str__(self) -> str:
        return str(self.number)


@dataclass(frozen=True, slots=True)
class Elsewhere:
    repository: Repository
    number: int

    @override
    def __str__(self) -> str:
        return f"{self.repository}#{self.number}"


type Native = Here | Elsewhere


@dataclass(frozen=True, slots=True)
class Record:
    id: IssueId
    locator: Locator
    created: UnixMillis
    native: NativeIssue
    parent: Native | None
    blocked_by: FrozenList[Native] | None


def u64_read(text: str) -> int | None:
    figures = text.removeprefix("+")
    if not (figures.isascii() and figures.isdigit()):
        return None
    significant = figures.lstrip("0")
    if len(significant) > len(str(U64_MAX)):
        return None
    value = int(significant or "0")
    return value if value <= U64_MAX else None


def native_read(text: str) -> Native | None:
    resource, separator, number_text = text.partition("#")
    if not separator:
        number = u64_read(text)
        return Here(number) if number is not None else None
    number = u64_read(number_text)
    repository = repository_parse(resource)
    if number is not None and isinstance(repository, Repository):
        return Elsewhere(repository, number)
    return None


def _located(
    native: Native, here: ProjectId, repositories: Repositories
) -> tuple[ProjectId | None, int]:
    match native:
        case Here(number=number):
            return here, number
        case Elsewhere(repository=repository, number=number):
            return repositories.project(repository), number


def native_key(
    native: Native, here: ProjectId, repositories: Repositories
) -> IssueKey | None:
    project, number = _located(native, here, repositories)
    issue = issue_number(number)
    match (project, issue):
        case (ProjectId(), IssueNumber()):
            return IssueKey(project, IssueId(str(issue)))
        case _:
            return None
