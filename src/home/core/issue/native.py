from dataclasses import dataclass, field, replace
from hashlib import sha256

from ordered import FrozenList, FrozenOrderedDict

lazy from home.core.clock import UnixMillis
lazy from home.core.issue_ids import IssueId

LENGTH_BYTES = 8


@dataclass(frozen=True, slots=True)
class NativeIssue:
    title: str
    issue_type: str | None
    body: str
    labels: FrozenList[str]
    open: bool
    reason: str | None
    board: FrozenOrderedDict[str, str] = field(
        default_factory=FrozenOrderedDict[str, str]
    )
    milestone: str | None = None


@dataclass(frozen=True, slots=True)
class IssueCreate:
    title: str
    body: str
    labels: FrozenList[str]
    issue_type: str | None


@dataclass(frozen=True, slots=True)
class Opened:
    id: IssueId
    native: NativeIssue


@dataclass(frozen=True, slots=True)
class Openings:
    found: FrozenList[Opened] = field(default_factory=FrozenList[Opened])
    newest: UnixMillis | None = None


@dataclass(frozen=True, slots=True)
class AddLabel:
    name: str


@dataclass(frozen=True, slots=True)
class RemoveLabel:
    name: str


@dataclass(frozen=True, slots=True)
class Title:
    before: str
    to: str


@dataclass(frozen=True, slots=True)
class Body:
    before: str
    to: str


@dataclass(frozen=True, slots=True)
class Close:
    reason: str
    was: str | None


@dataclass(frozen=True, slots=True)
class Reopen:
    was: str | None


@dataclass(frozen=True, slots=True)
class IssueType:
    before: str | None
    to: str


@dataclass(frozen=True, slots=True)
class Board:
    name: str
    before: str | None
    to: str


@dataclass(frozen=True, slots=True)
class Milestone:
    before: str | None
    to: str | None


type IssueWrite = (
    AddLabel
    | RemoveLabel
    | Title
    | Body
    | Close
    | Reopen
    | IssueType
    | Board
    | Milestone
)


def _field(text: str) -> bytes:
    raw = text.encode()
    return len(raw).to_bytes(LENGTH_BYTES, "big") + raw


def _optional(tag: bytes, text: str | None) -> bytes:
    return tag + _field(text) if text is not None else b""


def revision(issue: NativeIssue) -> str:
    parts = (
        _field(issue.title),
        _field(issue.body),
        bytes((int(issue.open), int(issue.reason is not None))),
        _optional(b"", issue.reason),
        _optional(b"type", issue.issue_type),
        *(_field(label) for label in sorted(issue.labels, key=str.encode)),
        *(
            _field(text)
            for pair in sorted(
                (name.encode(), name, value)
                for name, value in issue.board.items()
            )
            for text in pair[1:]
        ),
        _optional(b"milestone", issue.milestone),
    )
    return sha256(b"".join(parts)).hexdigest()


def _same_label(one: str, other: str) -> bool:
    return one.lower() == other.lower()


def labelled(issue: NativeIssue, name: str) -> bool:
    return any(_same_label(label, name) for label in issue.labels)


def _same_type(one: str, other: str) -> bool:
    return one.encode().lower() == other.encode().lower()


def _holds_label(write: AddLabel | RemoveLabel, issue: NativeIssue) -> bool:
    match write:
        case AddLabel(name):
            return labelled(issue, name)
        case RemoveLabel(name):
            return not labelled(issue, name)


def _holds_field(
    write: Title | Body | IssueType | Board | Milestone, issue: NativeIssue
) -> bool:
    match write:
        case Title(to=to):
            return issue.title == to
        case Body(to=to):
            return issue.body == to
        case IssueType(to=to):
            return issue.issue_type is not None and _same_type(
                issue.issue_type, to
            )
        case Board(name=name, to=to):
            return issue.board.get(name) == to
        case Milestone(to=to):
            return issue.milestone == to


def holds(write: IssueWrite, issue: NativeIssue) -> bool:
    match write:
        case AddLabel() | RemoveLabel():
            return _holds_label(write, issue)
        case Close():
            return not issue.open
        case Reopen():
            return issue.open
        case _:
            return _holds_field(write, issue)


def _board_before(
    issue: NativeIssue, name: str, was: str | None
) -> FrozenOrderedDict[str, str]:
    kept = dict(issue.board.items()) | ({name: was} if was is not None else {})
    return FrozenOrderedDict(
        sorted(
            (key, value)
            for key, value in kept.items()
            if key != name or was is not None
        )
    )


def _undone_label(
    write: AddLabel | RemoveLabel, issue: NativeIssue
) -> NativeIssue:
    match write:
        case AddLabel(name):
            return replace(
                issue,
                labels=FrozenList(
                    label
                    for label in issue.labels
                    if not _same_label(label, name)
                ),
            )
        case RemoveLabel(name):
            return replace(issue, labels=FrozenList((*issue.labels, name)))


def _undone_field(
    write: Title | Body | IssueType | Board | Milestone, issue: NativeIssue
) -> NativeIssue:
    match write:
        case Title(before=before):
            return replace(issue, title=before)
        case Body(before=before):
            return replace(issue, body=before)
        case IssueType(before=before):
            return replace(issue, issue_type=before)
        case Board(name=name, before=before):
            return replace(issue, board=_board_before(issue, name, before))
        case Milestone(before=before):
            return replace(issue, milestone=before)


def undone(write: IssueWrite, issue: NativeIssue) -> NativeIssue:
    match write:
        case AddLabel() | RemoveLabel():
            return _undone_label(write, issue)
        case Close(was=was):
            return replace(issue, open=True, reason=was)
        case Reopen(was=was):
            return replace(issue, open=False, reason=was)
        case _:
            return _undone_field(write, issue)
