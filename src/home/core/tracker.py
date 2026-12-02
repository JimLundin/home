from dataclasses import dataclass
from enum import Enum

from ordered import FrozenList, FrozenOrderedSet

from home.core.backend.root import debug_quoted
from home.core.clock import U64_MAX
from home.core.issue_ids import IssueId
lazy from home.core.ids import ProjectId
lazy from home.core.project import Project

GITHUB = "github"


def positive_number(text: str) -> int | None:
    if text.isascii() and text.isdigit() and not text.startswith("0"):
        number = int(text)
        return number if number <= U64_MAX else None
    return None


class Unread(Enum):
    UNTRACKED = "untracked"
    UNKNOWN = "unknown"

    def said(self, project: ProjectId | str, text: str) -> str:
        match self:
            case Unread.UNTRACKED:
                return f"{project} has no GitHub tracker"
            case Unread.UNKNOWN:
                return f"{debug_quoted(text)} is no issue ID of {project}"


@dataclass(frozen=True, slots=True)
class Ids:
    tracked: FrozenOrderedSet[ProjectId]

    def read(self, project: ProjectId, text: str) -> IssueId | Unread:
        if project not in self.tracked:
            return Unread.UNTRACKED
        if positive_number(text) is None:
            return Unread.UNKNOWN
        return IssueId(text)


def ids_of(projects: FrozenList[Project]) -> Ids:
    return Ids(
        FrozenOrderedSet(
            sorted(
                project.key
                for project in projects
                if (tracker := project.backends.tracker) is not None
                and tracker.adapter == GITHUB
            )
        )
    )
