from dataclasses import dataclass
from enum import Enum
from typing import Annotated, override

from ordered import FrozenList
from pydantic import BaseModel, BeforeValidator, Field
from pydantic_core import PydanticCustomError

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


def _worded(words: FrozenList[str], value: object) -> object:
    match value:
        case str() as text if text not in words:
            msg = "unknown_variant"
            raise PydanticCustomError(
                msg,
                "unknown variant `{text}`, expected one of {expected}",
                {"text": text, "expected": ", ".join(f"`{w}`" for w in words)},
            )
        case _:
            return value


KIND_WORDS = FrozenList(kind.value for kind in ChangeKind)

TAG_WORDS = FrozenList(tag.value for tag in Tag)


def _kind_worded(value: object) -> object:
    return _worded(KIND_WORDS, value)


def _tag_worded(value: object) -> object:
    return _worded(TAG_WORDS, value)


def _is_none(value: object) -> bool:
    return value is None


class Change(BaseModel, frozen=True, extra="forbid"):
    code: CodeRef
    note: str
    tag: Annotated[Tag, BeforeValidator(_tag_worded)] | None = Field(
        default=None, exclude_if=_is_none
    )

    def markdown(self) -> str:
        tag = f" ({self.tag.value})" if self.tag is not None else ""
        return f"- {self.code.link()}: {self.note}{tag}\n"


class ChangeGroup(BaseModel, frozen=True, extra="forbid"):
    kind: Annotated[ChangeKind, BeforeValidator(_kind_worded)]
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
class Twice:
    kind: ChangeKind

    @override
    def __str__(self) -> str:
        return f"the `{self.kind.value}` group comes twice: merge them into one"


type ChangesError = OutOfOrder | Twice


def _misplaced(before: ChangeKind, after: ChangeKind) -> ChangesError | None:
    if after == before:
        return Twice(after)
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
