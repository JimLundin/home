from dataclasses import dataclass, field
from enum import Enum
from typing import override

from ordered import FrozenList

lazy from home.core.canvas.root import CanvasError, CanvasName


class StrayReason(Enum):
    UNNAMED = "isn't a canvas: name it in lowercase words joined by `-`, or move it out of the issue"
    FOLDER = "is a folder, and an issue's folder holds only canvases: move it out of the issue"
    NOT_AN_ISSUE = (
        "isn't an issue: keep canvases under an issue's id, or remove it"
    )
    UNREADABLE = "holds a canvas marker but no canvas data: put the canvas again, or delete the comment"
    REPEATED = "holds a canvas an earlier comment already holds: delete it"

    @override
    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Stray:
    place: str
    reason: StrayReason


@dataclass(frozen=True, slots=True)
class Held[T]:
    canvases: FrozenList[T] = field(default_factory=FrozenList[T])
    strays: FrozenList[Stray] = field(default_factory=FrozenList[Stray])


@dataclass(frozen=True, slots=True)
class Broken:
    name: CanvasName
    error: CanvasError
