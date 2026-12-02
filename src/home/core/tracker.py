from dataclasses import dataclass, field
from enum import Enum

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import debug_quoted
from home.core.clock import U64_MAX
from home.core.ids import MARKDOWN_TRACKER, ProjectId, slug_read
from home.core.issue_ids import IssueId
lazy from home.core.project import Project


class IdKind(Enum):
    SLUG = "slug"
    NUMBER = "number"


def positive_number(text: str) -> int | None:
    if text.isascii() and text.isdigit() and not text.startswith("0"):
        number = int(text)
        return number if number <= U64_MAX else None
    return None


@dataclass(frozen=True, slots=True)
class Issuer:
    adapter: str
    kind: IdKind

    def read(self, text: str) -> IssueId | None:
        match self.kind:
            case IdKind.SLUG:
                slug = slug_read(text)
                return IssueId(slug.text) if slug is not None else None
            case IdKind.NUMBER:
                number = positive_number(text)
                return IssueId(text) if number is not None else None


MARKDOWN = Issuer(MARKDOWN_TRACKER, IdKind.SLUG)


class Unread(Enum):
    UNTRACKED = "untracked"
    UNKNOWN = "unknown"

    def said(self, project: ProjectId | str, text: str) -> str:
        match self:
            case Unread.UNTRACKED:
                return f"no tracker of {project} reads issue IDs"
            case Unread.UNKNOWN:
                return f"{debug_quoted(text)} is no issue ID of {project}"


type _Entry = tuple[ProjectId, Issuer | None]


def _project_of(entry: _Entry) -> ProjectId:
    project, _ = entry
    return project


def _by_project(
    entries: FrozenList[_Entry],
) -> FrozenOrderedDict[ProjectId, Issuer | None]:
    return FrozenOrderedDict(sorted(entries, key=_project_of))


@dataclass(frozen=True, slots=True)
class Ids:
    issuers: FrozenOrderedDict[ProjectId, Issuer | None] = field(
        default_factory=FrozenOrderedDict[ProjectId, Issuer | None]
    )

    def with_(self, project: ProjectId, issuer: Issuer) -> Ids:
        others = FrozenList(
            entry
            for entry in self.issuers.items()
            if _project_of(entry) != project
        )
        return Ids(_by_project(FrozenList((*others, (project, issuer)))))

    def read(self, project: ProjectId, text: str) -> IssueId | Unread:
        issuer = self.issuers.get(project, MARKDOWN)
        if issuer is None:
            return Unread.UNTRACKED
        read = issuer.read(text)
        return read if read is not None else Unread.UNKNOWN


@dataclass(frozen=True, slots=True)
class Issuers:
    configured: FrozenList[Issuer] = field(default_factory=FrozenList[Issuer])

    def ids(self, projects: FrozenList[Project]) -> Ids:
        return Ids(
            _by_project(
                FrozenList(
                    (
                        project.key,
                        next(
                            (
                                issuer
                                for issuer in self.configured
                                if issuer.adapter == tracker.adapter
                            ),
                            None,
                        ),
                    )
                    for project in projects
                    if (tracker := project.backends.tracker) is not None
                )
            )
        )
