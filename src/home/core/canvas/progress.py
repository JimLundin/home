from dataclasses import dataclass
from typing import Annotated, override

from pydantic import BaseModel, Discriminator, Tag

from home.core.canvas.wire import U64, U64_MAX, Listed, lone_key

CELLS = 10


class Counted(BaseModel, frozen=True, extra="forbid"):
    done: U64
    total: U64


class Stretch(BaseModel, frozen=True, extra="forbid"):
    label: str
    done: U64
    total: U64


class CountBar(BaseModel, frozen=True, extra="forbid"):
    count: Counted


class StretchesBar(BaseModel, frozen=True, extra="forbid"):
    stretches: Listed[Stretch]


type Bar = Annotated[
    Annotated[CountBar, Tag("count")]
    | Annotated[StretchesBar, Tag("stretches")],
    Discriminator(lone_key),
]


@dataclass(frozen=True, slots=True)
class OverTotal:
    label: str
    done: int
    total: int

    @override
    def __str__(self) -> str:
        return f"`{self.label}` has {self.done} done of {self.total}: make `done` at most `total`"


type ProgressError = OverTotal


def _over(label: str, done: int, total: int) -> OverTotal | None:
    return OverTotal(label, done, total) if done > total else None


def _drawn(done: int, total: int) -> str:
    filled = min(done * CELLS, U64_MAX) // total if total else 0
    empty = max(CELLS - filled, 0)
    return f"`{'█' * filled}{'░' * empty}` {done}/{total}"


class Progress(BaseModel, frozen=True, extra="forbid"):
    label: str
    bar: Bar

    def check(self) -> ProgressError | None:
        match self.bar:
            case CountBar(count=Counted(done=done, total=total)):
                return _over(self.label, done, total)
            case StretchesBar(stretches=stretches):
                return next(
                    (
                        found
                        for found in (
                            _over(stretch.label, stretch.done, stretch.total)
                            for stretch in stretches
                        )
                        if found is not None
                    ),
                    None,
                )

    def markdown(self) -> str:
        match self.bar:
            case CountBar(count=Counted(done=done, total=total)):
                return f"**{self.label}** {_drawn(done, total)}\n"
            case StretchesBar(stretches=stretches):
                lines = "".join(
                    f"- {stretch.label} {_drawn(stretch.done, stretch.total)}\n"
                    for stretch in stretches
                )
                return f"**{self.label}**\n\n{lines}"
