from dataclasses import dataclass
from typing import Annotated
lazy from collections.abc import Sequence

from pydantic import BaseModel, Field

from home.core.backend.root import RUST_WHITESPACE, debug_quoted
from home.core.milestone.root import Due, Milestone, Record, State, due_parse
from home.core.refusal import Refused
lazy from home.core.github.access import Repository

DATE_LENGTH = 10

U64 = Annotated[int, Field(strict=True, ge=0, le=2**64 - 1)]

OPEN = "open"

CLOSED = "closed"


class Native(BaseModel, frozen=True):
    number: U64
    title: str
    state: str
    description: str | None = None
    due_on: str | None = None


class Write(BaseModel, frozen=True):
    title: str
    state: str
    description: str
    due_on: str | None


class Assign(BaseModel, frozen=True):
    milestone: U64 | None


@dataclass(frozen=True, slots=True)
class _Stamp:
    title: str
    text: str

    def due(self) -> Due | Refused:
        found = due_parse(self.text[:DATE_LENGTH])
        if found is not None:
            return found
        return Refused(
            f"milestone {debug_quoted(self.title)} is due on {debug_quoted(self.text)}, which isn't a date"
        )


def route(repository: Repository) -> str:
    return f"/repos/{repository.owner}/{repository.name}/milestones"


def _state(native: Native) -> State | Refused:
    match native.state:
        case "open":
            return State.OPEN
        case "closed":
            return State.CLOSED
        case other:
            return Refused(
                f"milestone {debug_quoted(native.title)} has the unknown state {debug_quoted(other)}"
            )


def _due(native: Native) -> Due | Refused | None:
    return (
        _Stamp(native.title, native.due_on).due()
        if native.due_on is not None
        else None
    )


def record(native: Native) -> Record | Refused:
    state = _state(native)
    if isinstance(state, Refused):
        return state
    due = _due(native)
    if isinstance(due, Refused):
        return due
    return Record(
        str(native.number),
        Milestone(
            native.title,
            due,
            state,
            (native.description or "").strip(RUST_WHITESPACE),
        ),
    )


def write(milestone: Milestone) -> Write:
    return Write(
        title=milestone.title,
        state=OPEN if milestone.state is State.OPEN else CLOSED,
        description=milestone.description,
        due_on=f"{milestone.due}T00:00:00Z"
        if milestone.due is not None
        else None,
    )


def numbered(held: Sequence[Native], title: str) -> int | None:
    return next(
        (native.number for native in held if native.title == title), None
    )
