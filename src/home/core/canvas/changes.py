from dataclasses import dataclass
from enum import Enum
from typing import override

from ordered import FrozenList
from pydantic import BaseModel, Field

lazy from home.core.canvas.code import CodeRef
lazy from home.core.canvas.wire import Listed


class ChangeKind(Enum):
    CORE = "core"
    WIRING = "wiring"
    MECHANICAL = "mechanical"


class Tag(Enum):
    SUBTLE = "subtle"
    BREAKING = "breaking"
    RACE = "race"
    PERF = "perf"


KINDS = FrozenList(ChangeKind)


def _is_none(value: object) -> bool:
    return value is None


class Change(BaseModel, frozen=True, extra="forbid"):
    code: CodeRef
    note: str
    tag: Tag | None = Field(default=None, exclude_if=_is_none)

    def markdown(self) -> str:
        tag = f" ({self.tag.value})" if self.tag is not None else ""
        return f"- {self.code.link()}: {self.note}{tag}\n"


class ChangeGroup(BaseModel, frozen=True, extra="forbid"):
    kind: ChangeKind
    entries: Listed[Change]

    def markdown(self) -> str:
        entries = "".join(change.markdown() for change in self.entries)
        return f"**{self.kind.value.capitalize()}**\n\n{entries}"


@dataclass(frozen=True, slots=True)
class OutOfOrder:
    kind: ChangeKind
    after: ChangeKind

    @override
    def __str__(self) -> str:
        return f"the `{self.kind.value}` group comes after `{self.after.value}`: order the groups core, wiring, mechanical"


@dataclass(frozen=True, slots=True)
class KindTwice:
    kind: ChangeKind

    @override
    def __str__(self) -> str:
        return f"the `{self.kind.value}` group comes twice: merge them into one"


type ChangesError = OutOfOrder | KindTwice


def _misplaced(before: ChangeKind, after: ChangeKind) -> ChangesError | None:
    if after == before:
        return KindTwice(after)
    if KINDS.index(after) < KINDS.index(before):
        return OutOfOrder(after, before)
    return None


class Changes(BaseModel, frozen=True, extra="forbid"):
    groups: Listed[ChangeGroup]

    def check(self) -> ChangesError | None:
        return next(
            (
                found
                for before, after in zip(
                    self.groups, self.groups[1:], strict=False
                )
                if (found := _misplaced(before.kind, after.kind)) is not None
            ),
            None,
        )

    def markdown(self) -> str:
        return "\n".join(group.markdown() for group in self.groups)
