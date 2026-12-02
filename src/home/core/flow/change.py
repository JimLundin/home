from dataclasses import dataclass
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.backend.root import RUST_WHITESPACE
from home.core.calendar import civil
from home.core.flow.vocabulary import Flow, Shape
from home.core.issue.model import (
    Bool,
    ChecklistChange,
    Datum,
    Entry,
    IssueChange,
    NewIssue,
    Part,
    SetField,
    Text,
    Texts,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.milestone.root import FIELD
lazy from home.core.ids import ProjectId
lazy from home.core.issue.observation import Observation

if TYPE_CHECKING:
    from home.core.canvas.root import CanvasFile, CanvasKey
    from home.core.clock import UnixMillis, UnixSecs

SECONDS_PER_DAY = 86_400

SECONDS_PER_HOUR = 3600

SECONDS_PER_MINUTE = 60

DRAFT = IssueId("new")


@dataclass(frozen=True, slots=True)
class EditNew:
    issue: NewIssue


@dataclass(frozen=True, slots=True)
class EditChange:
    project: ProjectId
    id: IssueId
    changes: FrozenList[IssueChange]


type Edit = EditNew | EditChange


@dataclass(frozen=True, slots=True)
class Context:
    now: UnixMillis
    by: str


@dataclass(frozen=True, slots=True)
class MutationSet:
    field: str
    value: Datum


@dataclass(frozen=True, slots=True)
class MutationRelate:
    relation: str
    many: bool
    targets: FrozenList[IssueKey]


@dataclass(frozen=True, slots=True)
class MutationTitle:
    text: str


@dataclass(frozen=True, slots=True)
class MutationMove:
    part: Part
    to: str


@dataclass(frozen=True, slots=True)
class MutationBody:
    text: str


@dataclass(frozen=True, slots=True)
class MutationChecklist:
    change: ChecklistChange


@dataclass(frozen=True, slots=True)
class MutationNote:
    entry: Entry


type Mutation = (
    MutationSet
    | MutationRelate
    | MutationTitle
    | MutationMove
    | MutationBody
    | MutationChecklist
    | MutationNote
)


@dataclass(frozen=True, slots=True)
class Change:
    observation: Observation
    created: bool
    mutations: FrozenList[Mutation]


@dataclass(frozen=True, slots=True)
class CanvasWrite:
    key: CanvasKey
    file: CanvasFile


@dataclass(frozen=True, slots=True)
class Planned:
    change: Change
    subject: str
    warnings: FrozenList[str]


def edit_key(edit: Edit) -> IssueKey:
    match edit:
        case EditNew(issue):
            return IssueKey(issue.project, DRAFT)
        case EditChange(project, identity, _):
            return IssueKey(project, identity)


def _set_fields(edit: Edit) -> FrozenList[str]:
    match edit:
        case EditNew(issue):
            return FrozenList(name for name, _ in issue.fields)
        case EditChange(_, _, changes):
            return FrozenList(
                change.field
                for change in changes
                if isinstance(change, SetField)
            )


def names_milestone(edit: Edit) -> bool:
    return FIELD in _set_fields(edit)


def relates_hierarchy(edit: Edit, flow: Flow) -> bool:
    fields = _set_fields(edit)
    return any(
        relation.name in fields and relation.shape is Shape.HIERARCHY
        for relation in flow.relations
    )


def said(value: Datum) -> str:
    match value:
        case Text(text):
            return text
        case Texts(texts):
            return ",".join(texts)
        case Bool(flag):
            return "true" if flag else "false"


def normalized(value: Datum) -> Datum:
    match value:
        case Text(text):
            return Text(text.strip(RUST_WHITESPACE))
        case Texts(texts):
            trimmed = (text.strip(RUST_WHITESPACE) for text in texts)
            return Texts(FrozenList(text for text in trimmed if text))
        case Bool():
            return value


def stamp(at: UnixSecs) -> str:
    seconds = at.value
    year, month, day = civil(seconds // SECONDS_PER_DAY)
    of_day = seconds % SECONDS_PER_DAY
    hours = of_day // SECONDS_PER_HOUR
    minutes = of_day % SECONDS_PER_HOUR // SECONDS_PER_MINUTE
    return (
        f"{year:04}-{month:02}-{day:02}T{hours:02}:{minutes:02}:"
        f"{of_day % SECONDS_PER_MINUTE:02}Z"
    )
