import calendar
from dataclasses import dataclass, replace
from datetime import MINYEAR, date, datetime
from enum import Enum
from typing import TYPE_CHECKING, override
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel

from home.core.backend.root import RUST_WHITESPACE, debug_quoted
from home.core.issue.body import body_of
from home.core.issue.document import document_new, document_of, toml_string
from home.core.issue.model import TITLE, issue_text
from home.core.refusal import Refused
lazy from home.core.canvas.wire import Listed
lazy from home.core.decoding import TomlValue
lazy from home.core.flow.vocabulary import Flow, Shape
lazy from home.core.issue.model import Issue
lazy from home.core.issue_ids import IssueKey

if TYPE_CHECKING:
    from home.core.ids import ProjectId, Slug

LIST = "home milestone list <project>"

NEW = "home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]"

SHOW = "home milestone show <project> <title>"

CLOSE = "home milestone close <project> <title> <reason>..."

USAGES = FrozenOrderedDict({"new": NEW, "show": SHOW, "close": CLOSE})

STATE = "state"

DUE = "due"

FIELD = "milestone"

DUE_PREFIX = "due="

FILE_OPTION = "--file"

YEAR_DIGITS = 4

PART_DIGITS = 2

MONTHS = 12


class State(Enum):
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True, order=True, slots=True)
class Due:
    year: int
    month: int
    day: int

    @override
    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


def _digits(part: str, length: int) -> bool:
    return len(part) == length and part.isascii() and part.isdigit()


def _due_of(year: int, month: int, day: int) -> Due | None:
    if year < MINYEAR or not 1 <= month <= MONTHS:
        return None
    _, last = calendar.monthrange(year, month)
    return Due(year, month, day) if 1 <= day <= last else None


def due_parse(text: str) -> Due | None:
    match text.split("-"):
        case [year, month, day] if (
            _digits(year, YEAR_DIGITS)
            and _digits(month, PART_DIGITS)
            and _digits(day, PART_DIGITS)
        ):
            return _due_of(int(year), int(month), int(day))
        case _:
            return None


@dataclass(frozen=True, slots=True)
class Milestone:
    title: str
    due: Due | None
    state: State
    description: str


@dataclass(frozen=True, slots=True)
class Record:
    key: str
    milestone: Milestone


@dataclass(frozen=True, slots=True)
class Tally:
    open: int = 0
    closed: int = 0


@dataclass(frozen=True, slots=True)
class Entry:
    milestone: Milestone
    tally: Tally


@dataclass(frozen=True, slots=True)
class Listing:
    milestones: FrozenList[Entry]


@dataclass(frozen=True, slots=True)
class Kept:
    project: ProjectId
    milestones: FrozenList[Record] | Refused


class EntryWire(BaseModel, frozen=True):
    title: str
    due: str | None
    state: State
    description: str
    open: int
    closed: int


class ListingWire(BaseModel, frozen=True):
    milestones: Listed[EntryWire]


def _place(record: Record) -> tuple[int, int, int, int, str]:
    due = record.milestone.due
    if due is None:
        return 1, 0, 0, 0, record.milestone.title
    return 0, due.year, due.month, due.day, record.milestone.title


def ordered(records: Sequence[Record]) -> FrozenList[Record]:
    return FrozenList(sorted(records, key=_place))


def listing_of(
    records: Sequence[Record], tallies: FrozenOrderedDict[str, Tally]
) -> Listing:
    return Listing(
        FrozenList(
            Entry(
                record.milestone, tallies.get(record.milestone.title, Tally())
            )
            for record in ordered(records)
        )
    )


def listing_wire(listing: Listing) -> ListingWire:
    return ListingWire(
        milestones=FrozenList(
            EntryWire(
                title=entry.milestone.title,
                due=str(entry.milestone.due)
                if entry.milestone.due is not None
                else None,
                state=entry.milestone.state,
                description=entry.milestone.description,
                open=entry.tally.open,
                closed=entry.tally.closed,
            )
            for entry in listing.milestones
        )
    )


@dataclass(frozen=True, slots=True)
class AskedList:
    project: str


@dataclass(frozen=True, slots=True)
class AskedNew:
    project: str
    title: str
    due: Due | None
    file: str | None


@dataclass(frozen=True, slots=True)
class AskedShow:
    project: str
    title: str


@dataclass(frozen=True, slots=True)
class AskedClose:
    project: str
    title: str
    reason: str


type Asked = AskedList | AskedNew | AskedShow | AskedClose


def _opening(project: str, title: str, options: Sequence[str]) -> Asked | None:
    due: Due | None = None
    file: str | None = None
    rest = list(options)
    while rest:
        match rest:
            case [pair, *tail] if pair.startswith(DUE_PREFIX) and due is None:
                due = due_parse(pair.removeprefix(DUE_PREFIX))
                if due is None:
                    return None
                rest = tail
            case [flag, path, *tail] if flag == FILE_OPTION and file is None:
                file = path
                rest = tail
            case _:
                return None
    return AskedNew(project, title, due, file)


def _well_formed(command: str, rest: Sequence[str]) -> Asked | None:
    match (command, list(rest)):
        case ("list", [project]):
            return AskedList(project)
        case ("new", [project, title, *options]) if title:
            return _opening(project, title, options)
        case ("show", [project, title]):
            return AskedShow(project, title)
        case ("close", [project, title, first, *more]):
            return AskedClose(project, title, " ".join((first, *more)))
        case _:
            return None


def _asked_command(command: str, rest: Sequence[str]) -> Asked | Refused:
    found = _well_formed(command, rest)
    return found if found is not None else Refused(USAGES.get(command, LIST))


def asked(args: Sequence[str]) -> Asked | Refused | None:
    match list(args):
        case ["milestone", command, *rest]:
            return _asked_command(command, rest)
        case _:
            return None


def opened(
    project: str,
    held: Sequence[Record],
    title: str,
    due: Due | None,
    description: str,
) -> Milestone | Refused:
    trimmed = title.strip(RUST_WHITESPACE)
    if any(record.milestone.title == trimmed for record in held):
        return Refused(
            f"{project} already has a milestone {debug_quoted(trimmed)}"
        )
    return Milestone(
        trimmed, due, State.OPEN, description.rstrip(RUST_WHITESPACE)
    )


def named(project: str, held: Sequence[Record], title: str) -> Record | Refused:
    found = next(
        (record for record in held if record.milestone.title == title), None
    )
    if found is not None:
        return found
    known = [debug_quoted(record.milestone.title) for record in ordered(held)]
    if not known:
        return Refused(
            f"{project} has no milestones, so none is {debug_quoted(title)}"
        )
    return Refused(
        f"{project} has no milestone {debug_quoted(title)}; its milestones are {', '.join(known)}"
    )


def closed(record: Record) -> Record | Refused:
    if record.milestone.state is State.CLOSED:
        return Refused(
            f"milestone {debug_quoted(record.milestone.title)} is already closed"
        )
    return replace(
        record, milestone=replace(record.milestone, state=State.CLOSED)
    )


def opening_message(milestone: Milestone) -> str:
    return f"Open milestone {milestone.title}"


def closing_message(milestone: Milestone, reason: str) -> str:
    return f"Close milestone {milestone.title}: {reason.strip(RUST_WHITESPACE)}"


def fresh(candidates: Sequence[Slug], held: Sequence[Record]) -> Slug | None:
    return next(
        (
            slug
            for slug in candidates
            if all(record.key != slug.text for record in held)
        ),
        None,
    )


def encode(milestone: Milestone) -> str:
    front = [
        (TITLE, toml_string(milestone.title)),
        (STATE, toml_string(milestone.state.value)),
        *([(DUE, str(milestone.due))] if milestone.due is not None else []),
    ]
    body = f"\n{milestone.description}\n" if milestone.description else ""
    return document_new(FrozenList(front), body_of(body)).text()


def _due_from(value: TomlValue | None) -> Due | Refused:
    match value:
        case datetime():
            return Refused("its due date isn't a date")
        case date():
            return _due_of(value.year, value.month, value.day) or Refused(
                "its due date isn't a date"
            )
        case _:
            return Refused("its due date isn't a date")


def _state_from(value: TomlValue | None) -> State | Refused:
    match value:
        case "open":
            return State.OPEN
        case "closed":
            return State.CLOSED
        case _:
            return Refused("its state is neither open nor closed")


def decode(text: str) -> Milestone | Refused:
    document = document_of(text)
    if isinstance(document, Refused):
        return document
    front = document.front_matter()
    if isinstance(front, Refused):
        return front
    if front.title is None or not front.title.strip(RUST_WHITESPACE):
        return Refused("it has no title")
    state = _state_from(front.rest.get(STATE))
    if isinstance(state, Refused):
        return state
    due = _due_from(front.rest.get(DUE)) if DUE in front.rest else None
    if isinstance(due, Refused):
        return due
    return Milestone(
        front.title, due, state, document.body.text().strip(RUST_WHITESPACE)
    )


def own(issue: Issue) -> str | None:
    title = issue_text(issue, FIELD)
    trimmed = title.strip(RUST_WHITESPACE) if title is not None else ""
    return trimmed or None


def followed(flow: Flow, issue: Issue) -> IssueKey | None:
    return next(
        (
            first
            for relation in flow.relations
            if relation.shape is Shape.HIERARCHY
            and relation.starts_from(issue.kind)
            for first in issue.links.get(relation.name, FrozenList())[:1]
        ),
        None,
    )
