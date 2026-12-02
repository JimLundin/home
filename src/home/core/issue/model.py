from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from ordered import FrozenList

lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId
lazy from home.core.issue_ids import IssueId, IssueKey

if TYPE_CHECKING:
    from ordered import FrozenOrderedDict

ID = "id"

TITLE = "title"

KIND = "kind"

STATUS = "status"

STAGE = "stage"

ARROW = "→"


@dataclass(frozen=True, slots=True)
class Text:
    value: str


@dataclass(frozen=True, slots=True)
class Texts:
    values: FrozenList[str]


@dataclass(frozen=True, slots=True)
class Bool:
    flag: bool


type Datum = Text | Texts | Bool


@dataclass(frozen=True, slots=True)
class Section:
    heading: str
    text: str


@dataclass(frozen=True, slots=True)
class Note:
    id: str
    author: str
    created: UnixMillis
    text: str


@dataclass(frozen=True, slots=True)
class Issue:
    id: IssueId
    project: ProjectId
    created: UnixMillis | None
    title: str
    kind: str
    status: str
    stage: str | None
    fields: FrozenOrderedDict[str, Datum]
    links: FrozenOrderedDict[str, FrozenList[IssueKey]]
    body: str
    sections: FrozenList[Section]
    notes: FrozenList[Note]
    branch: str
    labels: FrozenList[str] = field(default_factory=FrozenList[str])
    assignees: FrozenList[str] = field(default_factory=FrozenList[str])


@dataclass(frozen=True, slots=True)
class NewIssue:
    project: ProjectId
    kind: str
    title: str
    fields: FrozenList[tuple[str, Datum]]


class Part(Enum):
    STAGE = "Stage"
    STATUS = "Status"


@dataclass(frozen=True, slots=True)
class Move:
    part: Part
    to: str
    reason: str
    signed_off: bool


@dataclass(frozen=True, slots=True)
class SetField:
    field: str
    value: Datum


@dataclass(frozen=True, slots=True)
class Title:
    text: str


@dataclass(frozen=True, slots=True)
class CommentChange:
    text: str


@dataclass(frozen=True, slots=True)
class Body:
    text: str


type IssueChange = Move | SetField | Title | CommentChange | Body


def datum_text(datum: Datum) -> str | None:
    match datum:
        case Text(value):
            return value
        case Texts() | Bool():
            return None


def issue_text(issue: Issue, name: str) -> str | None:
    found = issue.fields.get(name)
    return datum_text(found) if found is not None else None
