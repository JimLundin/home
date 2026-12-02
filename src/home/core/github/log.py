from dataclasses import dataclass, field
lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.backend.root import RUST_WHITESPACE
from home.core.github.canvas import canvas_read
from home.core.issue.model import Entry, Note, entry_of
lazy from home.core.clock import UnixMillis

OPEN = "<!-- conductor-log\n"

CLOSE = "\n-->\n"


@dataclass(frozen=True, slots=True)
class Posted:
    id: str
    author: str
    created: UnixMillis
    body: str


@dataclass(frozen=True, slots=True)
class Log:
    entries: FrozenList[Entry] = field(default_factory=FrozenList[Entry])
    notes: FrozenList[Note] = field(default_factory=FrozenList[Note])


def log_comment(entry: Entry) -> str:
    return f"{OPEN}{CLOSE}{entry}\n"


def _said(body: str) -> str | None:
    if not body.startswith(OPEN):
        return None
    _, closed, said = body.removeprefix(OPEN).partition(CLOSE)
    return said if closed else None


def log_read(posted: Sequence[Posted]) -> Log:
    entries: FrozenList[Entry] = FrozenList()
    notes: FrozenList[Note] = FrozenList()
    for comment in posted:
        body = comment.body.replace("\r\n", "\n")
        if canvas_read(body) is not None:
            continue
        said = _said(body)
        if said is not None:
            entries = FrozenList((
                *entries,
                entry_of(said.strip(RUST_WHITESPACE)),
            ))
        else:
            notes = FrozenList((
                *notes,
                Note(comment.id, comment.author, comment.created, comment.body),
            ))
    return Log(entries, notes)
