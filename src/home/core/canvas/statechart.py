from dataclasses import dataclass
from operator import not_
from typing import override

from ordered import FrozenList
from pydantic import BaseModel, Field

from home.core.canvas.rules import (
    LongLabel,
    Twice,
    distinct,
    line,
    quoted,
    short,
)
lazy from home.core.canvas.wire import Listed


def _is_none(value: object) -> bool:
    return value is None


class State(BaseModel, frozen=True, extra="forbid"):
    id: str
    label: str
    marked: str | None = Field(default=None, exclude_if=_is_none)


class Transition(
    BaseModel,
    frozen=True,
    extra="forbid",
    validate_by_name=True,
    serialize_by_alias=True,
):
    from_: str = Field(validation_alias="from", serialization_alias="from")
    to: str
    event: str


@dataclass(frozen=True, slots=True)
class UnknownStart:
    start: str

    @override
    def __str__(self) -> str:
        return f"the statechart starts at `{self.start}`, which isn't a state: add the state or change `start`"


@dataclass(frozen=True, slots=True)
class UnknownFrom:
    state: str

    @override
    def __str__(self) -> str:
        return f"a transition comes from `{self.state}`, which isn't a state: add the state or change the transition"


@dataclass(frozen=True, slots=True)
class UnknownTo:
    state: str

    @override
    def __str__(self) -> str:
        return f"a transition goes to `{self.state}`, which isn't a state: add the state or change the transition"


@dataclass(frozen=True, slots=True)
class PathStart:
    start: str
    first: str

    @override
    def __str__(self) -> str:
        return f"the path begins at `{self.first}`, but the statechart starts at `{self.start}`: begin the path with `{self.start}`"


@dataclass(frozen=True, slots=True)
class OffPath:
    from_: str
    to: str

    @override
    def __str__(self) -> str:
        return f"the path goes from `{self.from_}` to `{self.to}`, but no transition does: add that transition or change the path"


type StatechartError = (
    UnknownStart | UnknownFrom | UnknownTo | PathStart | OffPath
)


@dataclass(frozen=True, slots=True)
class Walk:
    start: int
    steps: FrozenList[tuple[int, int]]
    path: FrozenList[int]


def spoken(text: str) -> str:
    return line(text).replace(":", "#58;")


def styled(ids: FrozenList[str], name: str, style: str) -> FrozenList[str]:
    if not ids:
        return FrozenList()
    return FrozenList([
        f"classDef {name} {style}",
        f"class {','.join(ids)} {name}",
    ])


class Statechart(BaseModel, frozen=True, extra="forbid"):
    states: Listed[State]
    start: str
    transitions: Listed[Transition]
    path: Listed[str] = Field(default_factory=FrozenList[str], exclude_if=not_)

    def check(self) -> Twice | LongLabel | StatechartError | None:
        return (
            distinct("state", [state.id for state in self.states])
            or short(self._labels())
            or _failure(self._walked())
        )

    def mermaid(self) -> str:
        match self._walked():
            case Walk() as walk:
                return self._drawn(walk)
            case _:
                return self._drawn(Walk(0, FrozenList(), FrozenList()))

    def _labels(self) -> FrozenList[str]:
        return FrozenList([
            *(
                text
                for state in self.states
                for text in (state.label, state.marked)
                if text is not None
            ),
            *(transition.event for transition in self.transitions),
        ])

    def _index(self, name: str) -> int | None:
        return next(
            (at for at, state in enumerate(self.states) if state.id == name),
            None,
        )

    def _walked(self) -> Walk | StatechartError:
        start = self._index(self.start)
        if start is None:
            return UnknownStart(self.start)
        steps = self._steps()
        match steps:
            case FrozenList():
                walked = self._path(start, steps)
            case _:
                return steps
        match walked:
            case FrozenList():
                return Walk(start, steps, walked)
            case _:
                return walked

    def _step(
        self, transition: Transition
    ) -> tuple[int, int] | StatechartError:
        source = self._index(transition.from_)
        target = self._index(transition.to)
        if source is None:
            return UnknownFrom(transition.from_)
        if target is None:
            return UnknownTo(transition.to)
        return (source, target)

    def _steps(self) -> FrozenList[tuple[int, int]] | StatechartError:
        steps: list[tuple[int, int]] = []
        for transition in self.transitions:
            step = self._step(transition)
            match step:
                case (source, target):
                    steps.append((source, target))
                case _:
                    return step
        return FrozenList(steps)

    def _path(
        self, start: int, steps: FrozenList[tuple[int, int]]
    ) -> FrozenList[int] | StatechartError:
        match next(iter(self.path), None):
            case None:
                return FrozenList()
            case first if first != self.start:
                return PathStart(self.start, first)
            case _:
                return self._followed(start, steps)

    def _taken(
        self, source: str, target: str, steps: FrozenList[tuple[int, int]]
    ) -> int | OffPath:
        return next(
            (
                at
                for transition, (_, at) in zip(
                    self.transitions, steps, strict=True
                )
                if transition.from_ == source and transition.to == target
            ),
            OffPath(source, target),
        )

    def _followed(
        self, start: int, steps: FrozenList[tuple[int, int]]
    ) -> FrozenList[int] | StatechartError:
        reached = [start]
        for source, target in zip(self.path, self.path[1:], strict=False):
            taken = self._taken(source, target, steps)
            match taken:
                case OffPath():
                    return taken
                case at if at not in reached:
                    reached.append(at)
                case _:
                    pass
        return FrozenList(reached)

    def _drawn(self, walk: Walk) -> str:
        lines = [
            *(
                f"state {quoted(state.label)} as s{at}"
                for at, state in enumerate(self.states)
            ),
            f"[*] --> s{walk.start}",
            *(
                f"s{source} --> s{target} : {spoken(transition.event)}"
                for (source, target), transition in zip(
                    walk.steps, self.transitions, strict=False
                )
            ),
            *(
                f"note right of s{at} : {spoken(state.marked)}"
                for at, state in enumerate(self.states)
                if state.marked is not None
            ),
            *self._styles(walk),
        ]
        return (
            "```mermaid\nstateDiagram-v2\n    "
            + "\n    ".join(lines)
            + "\n```\n"
        )

    def _styles(self, walk: Walk) -> FrozenList[str]:
        marked = FrozenList(
            f"s{at}"
            for at, state in enumerate(self.states)
            if state.marked is not None
        )
        path = FrozenList(f"s{at}" for at in walk.path)
        return FrozenList([
            *styled(marked, "marked", "fill:#fde68a,stroke:#b45309"),
            *styled(path, "path", "stroke:#2563eb,stroke-width:3px"),
        ])


def _failure(walked: Walk | StatechartError) -> StatechartError | None:
    match walked:
        case Walk():
            return None
        case error:
            return error
