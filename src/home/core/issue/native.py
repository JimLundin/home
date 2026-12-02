from dataclasses import dataclass, field
from hashlib import sha256

from ordered import FrozenList, FrozenOrderedDict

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
    assignees: FrozenList[str] = field(default_factory=FrozenList[str])


@dataclass(frozen=True, slots=True)
class IssueCreate:
    title: str
    body: str
    labels: FrozenList[str]
    issue_type: str | None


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


@dataclass(frozen=True, slots=True)
class Reopen:
    pass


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
