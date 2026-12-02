from dataclasses import dataclass
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.backend.root import RUST_WHITESPACE
from home.core.calendar import civil
from home.core.flow.vocabulary import Flow, Shape
from home.core.issue.model import (
    Add,
    Bool,
    Check,
    Checklist,
    ChecklistChange,
    Datum,
    Entry,
    IssueChange,
    Move,
    NewIssue,
    NoteChange,
    Part,
    Remove,
    SetField,
    Text,
    Texts,
    Title,
)
from home.core.issue.model import Body as BodyChange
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


@dataclass(frozen=True, slots=True)
class EditNew:
    id: IssueId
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
        case EditNew(identity, issue):
            return IssueKey(issue.project, identity)
        case EditChange(project, identity, _):
            return IssueKey(project, identity)


def _set_fields(edit: Edit) -> FrozenList[str]:
    match edit:
        case EditNew(_, issue):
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


def _checklist_message(identity: IssueId, change: ChecklistChange) -> str:
    match change:
        case Add():
            return f"Add an item to issue {identity}"
        case Check(done=done):
            return (
                f"Check off an item of issue {identity}"
                if done
                else f"Uncheck an item of issue {identity}"
            )
        case Remove():
            return f"Remove an item from issue {identity}"


def _change_message(identity: IssueId, change: IssueChange) -> str:
    match change:
        case Move(_, to, _, _):
            return f"Move issue {identity} to {to}"
        case SetField(field, value):
            return f"Set the {field} of issue {identity} to {said(value)}"
        case Title(text):
            return f"Retitle issue {identity}: {text.strip(RUST_WHITESPACE)}"
        case BodyChange():
            return f"Describe issue {identity} anew"
        case NoteChange():
            return f"Note on issue {identity}"
        case Checklist(checklist):
            return _checklist_message(identity, checklist)


def message(edit: Edit) -> str:
    match edit:
        case EditNew(identity, issue):
            return (
                f"Open issue {identity}: {issue.title.strip(RUST_WHITESPACE)}"
            )
        case EditChange(_, identity, [change]):
            return _change_message(identity, change)
        case EditChange(_, identity, _):
            return f"Change issue {identity}"
