from dataclasses import dataclass, replace
from enum import Enum
from typing import override

from ordered import FrozenList, FrozenOrderedDict

lazy from home.core.canvas.root import CanvasEntry
lazy from home.core.clock import UnixMillis
lazy from home.core.ids import ProjectId
lazy from home.core.issue_ids import IssueId, IssueKey

SIGNATURE = "·"

ID = "id"

TITLE = "title"

KIND = "kind"

STATUS = "status"

STAGE = "stage"

ARROW = "→"

TIME_MARK = "T"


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
class NoteEvent:
    @override
    def __str__(self) -> str:
        return "note"


@dataclass(frozen=True, slots=True)
class Stage:
    before: str
    to: str

    @override
    def __str__(self) -> str:
        return f"stage {self.before}{ARROW}{self.to}"


@dataclass(frozen=True, slots=True)
class Status:
    before: str
    to: str

    @override
    def __str__(self) -> str:
        return f"status {self.before}{ARROW}{self.to}"


type LogEvent = NoteEvent | Stage | Status


@dataclass(frozen=True, slots=True)
class Entry:
    at: str | None
    by: str | None
    event: LogEvent
    text: str

    @override
    def __str__(self) -> str:
        if self.at is not None and self.by is not None:
            return f"{self.at} {self.by} {self.event}: {self.text}"
        return self.text


@dataclass(frozen=True, slots=True)
class ChecklistItem:
    done: bool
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
    checklist: FrozenList[ChecklistItem]
    log: FrozenList[Entry]
    notes: FrozenList[Note]
    branch: str
    canvases: FrozenList[CanvasEntry]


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
class Item:
    index: int
    seen: FrozenList[ChecklistItem] | None


@dataclass(frozen=True, slots=True)
class Add:
    text: str


@dataclass(frozen=True, slots=True)
class Check:
    item: Item
    done: bool


@dataclass(frozen=True, slots=True)
class Remove:
    item: Item


type ChecklistChange = Add | Check | Remove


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
class NoteChange:
    text: str


@dataclass(frozen=True, slots=True)
class Body:
    text: str


@dataclass(frozen=True, slots=True)
class Checklist:
    change: ChecklistChange


type IssueChange = Move | SetField | Title | NoteChange | Body | Checklist


def datum_text(datum: Datum) -> str | None:
    match datum:
        case Text(value):
            return value
        case Texts() | Bool():
            return None


def issue_text(issue: Issue, name: str) -> str | None:
    found = issue.fields.get(name)
    return datum_text(found) if found is not None else None


def issue_texts(issue: Issue, name: str) -> FrozenList[str]:
    match issue.fields.get(name):
        case Texts(values):
            return values
        case _:
            return FrozenList()


def moved_by_tracker(issue: Issue) -> Issue | None:
    last = next(reversed(issue.log), None)
    if last is None:
        return None
    match last.event:
        case Status(before, to) if (
            last.by is not None
            and to == issue.status
            and SIGNATURE not in last.by
        ):
            return replace(issue, status=before)
        case _:
            return None


def _event(words: FrozenList[str]) -> LogEvent | None:
    match words:
        case ["note"]:
            return NoteEvent()
        case ["stage", change]:
            before, arrow, after = change.partition(ARROW)
            return Stage(before, after) if arrow else None
        case ["status", change]:
            before, arrow, after = change.partition(ARROW)
            return Status(before, after) if arrow else None
        case _:
            return None


def _structured(line: str) -> Entry | None:
    head, separator, text = line.partition(": ")
    if not separator:
        return None
    at, *rest = head.split(" ")
    match rest:
        case [by, *words]:
            event = _event(FrozenList(words))
            if event is not None and TIME_MARK in at:
                return Entry(at, by, event, text)
            return None
        case _:
            return None


def entry_of(line: str) -> Entry:
    structured = _structured(line)
    return (
        structured
        if structured is not None
        else Entry(None, None, NoteEvent(), line)
    )
