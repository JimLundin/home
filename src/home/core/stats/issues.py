from dataclasses import dataclass
from itertools import chain, groupby
lazy from collections.abc import (
    Container,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
lazy from datetime import datetime

from ordered import FrozenList, FrozenOrderedDict, FrozenOrderedSet

from home.core.github import board
from home.core.github.mapping import read
from home.core.issue.native import NativeIssue
lazy from home.core.github.mapping.read import Reading

SOURCE = "github-issues:"

KIND = "kind"

STAGE = "stage"

STATUS = "status"

TYPE_SET = FrozenOrderedSet(("issue_type_added", "issue_type_changed"))

TYPE_REMOVED = "issue_type_removed"

TYPE_MOVES = FrozenOrderedSet((*TYPE_SET, TYPE_REMOVED))

STATUS_MOVES = FrozenOrderedSet((
    "project_v2_item_status_changed",
    "closed",
    "reopened",
))

OPEN = "open"

LATEST = (
    "select issue, field, arg_max(value, occurred_at) from issue_events"
    " where repo = ? group by issue, field"
)

INSERT = "insert into issue_events values (?, ?, ?, ?, ?)"


@dataclass(frozen=True, slots=True)
class IssueType:
    name: str


@dataclass(frozen=True, slots=True)
class EventIssue:
    number: int
    pull_request: object = None


@dataclass(frozen=True, slots=True)
class Event:
    event: str
    created_at: datetime
    issue: EventIssue | None = None
    issue_type: IssueType | None = None


@dataclass(frozen=True, slots=True)
class OptionName:
    raw: str


@dataclass(frozen=True, slots=True)
class Option:
    name: OptionName


@dataclass(frozen=True, slots=True)
class ItemField:
    name: str
    value: Option | None = None


@dataclass(frozen=True, slots=True)
class ItemIssue:
    number: int
    title: str
    state: str
    state_reason: str | None = None
    type: IssueType | None = None


@dataclass(frozen=True, slots=True)
class Item:
    updated_at: datetime
    content: ItemIssue
    fields: Sequence[ItemField] = ()


@dataclass(frozen=True, slots=True)
class Change:
    issue: int
    field: str
    value: str
    occurred_at: datetime


type Latest = Mapping[tuple[int, str], str]


def source(repo: str) -> str:
    return SOURCE + repo


def _on_issue(event: Event) -> int | None:
    issue = event.issue
    return (
        issue.number
        if issue is not None and issue.pull_request is None
        else None
    )


def _typed(reading: Reading, event: Event) -> Change | None:
    number = _on_issue(event)
    if number is None:
        return None
    match event:
        case Event(event=name, issue_type=IssueType(name=typed)) if (
            name in TYPE_SET
        ):
            kind = read.kind_named(reading.flow, typed)
        case Event(event=name) if name == TYPE_REMOVED:
            kind = read.kind_named(reading.flow, None)
        case _:
            return None
    return Change(number, KIND, kind, event.created_at)


def _moved_last(
    events: Iterable[Event], moves: Container[str]
) -> FrozenOrderedDict[int, datetime]:
    return FrozenOrderedDict(
        sorted(
            (number, event.created_at)
            for event in events
            if event.event in moves and (number := _on_issue(event)) is not None
        )
    )


def _native(item: Item) -> NativeIssue:
    issue = item.content
    return NativeIssue(
        title=issue.title,
        issue_type=issue.type.name if issue.type is not None else None,
        body="",
        labels=FrozenList(),
        open=issue.state == OPEN,
        reason=issue.state_reason,
        board=FrozenOrderedDict(
            (held.name, held.value.name.raw)
            for held in item.fields
            if held.value is not None
        ),
    )


def _held(
    reading: Reading,
    item: Item,
    statuses: Mapping[int, datetime],
    kinds: Mapping[int, datetime],
) -> FrozenList[Change]:
    number = item.content.number
    native = _native(item)
    status = read.status(native, reading).name
    stage = native.board.get(board.STAGE)
    return FrozenList(
        change
        for change in (
            Change(
                number,
                KIND,
                read.kind(reading.flow, native),
                kinds.get(number, item.updated_at),
            ),
            Change(
                number, STATUS, status, statuses.get(number, item.updated_at)
            )
            if status
            else None,
            Change(number, STAGE, stage, item.updated_at)
            if stage is not None
            else None,
        )
        if change is not None
    )


def observed(
    reading: Reading, events: Sequence[Event], items: Sequence[Item]
) -> FrozenList[Change]:
    statuses = _moved_last(events, STATUS_MOVES)
    kinds = _moved_last(events, TYPE_MOVES)
    return FrozenList(
        chain(
            (
                change
                for event in events
                if (change := _typed(reading, event)) is not None
            ),
            (
                change
                for item in items
                for change in _held(reading, item, statuses, kinds)
            ),
        )
    )


def _key(change: Change) -> tuple[int, str]:
    return change.issue, change.field


def _fresh(before: str | None, run: Sequence[Change]) -> Iterator[Change]:
    values = (before, *(change.value for change in run))
    return (
        change
        for previous, change in zip(values, run, strict=False)
        if change.value != previous
    )


def changes(latest: Latest, seen: Sequence[Change]) -> FrozenList[Change]:
    timed = sorted(seen, key=lambda each: each.occurred_at)
    return FrozenList(
        sorted(
            (
                change
                for key, run in groupby(sorted(timed, key=_key), _key)
                for change in _fresh(latest.get(key), FrozenList(run))
            ),
            key=lambda each: each.occurred_at,
        )
    )


def cursor(
    previous: datetime | None, events: Sequence[Event], items: Sequence[Item]
) -> datetime | None:
    times = (
        *(event.created_at for event in events),
        *(item.updated_at for item in items),
        *((previous,) if previous is not None else ()),
    )
    return max(times, default=None)


def items_filter(repo: str, since: datetime | None) -> str:
    updated = (
        f" updated:>={since.date().isoformat()}" if since is not None else ""
    )
    return f"is:issue repo:{repo}{updated}"


def row(repo: str, change: Change) -> FrozenList[object]:
    return FrozenList((
        repo,
        change.issue,
        change.field,
        change.value,
        change.occurred_at,
    ))
