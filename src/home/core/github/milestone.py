from dataclasses import dataclass
from typing import Annotated
lazy from collections.abc import Sequence
lazy from datetime import date

from pydantic import BaseModel, Field

from home.core.clock import U64_MAX
from home.core.milestone.root import Milestone, Record, State, due_parse
from home.core.refusal import Refused
lazy from home.core.github.access import Repository

DATE_LENGTH = 10

U64 = Annotated[int, Field(strict=True, ge=0, le=U64_MAX)]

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

    def due(self) -> date | Refused:
        found = due_parse(self.text[:DATE_LENGTH])
        if found is not None:
            return found
        return Refused(
            f'milestone "{self.title}" is due on "{self.text}", which isn\'t a date'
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
                f'milestone "{native.title}" has the unknown state "{other}"'
            )


def _due(native: Native) -> date | Refused | None:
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
        Milestone(native.title, due, state, (native.description or "").strip()),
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


def written(milestone: Milestone) -> str:
    return write(milestone).model_dump_json(exclude_none=True)


def numbered(held: Sequence[Native], title: str) -> int | None:
    return next(
        (native.number for native in held if native.title == title), None
    )
