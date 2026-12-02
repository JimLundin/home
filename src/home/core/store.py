from dataclasses import dataclass
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from home.core.canvas.root import CanvasError, CanvasKey


@dataclass(frozen=True, slots=True)
class Wrote:
    home_file: str | None = None


@dataclass(frozen=True, slots=True)
class StoreUnavailable:
    reason: str

    @override
    def __str__(self) -> str:
        return self.reason


@dataclass(frozen=True, slots=True)
class StoreRefused:
    key: CanvasKey
    reason: str

    @override
    def __str__(self) -> str:
        return f"canvas {self.key.name} of {self.key.project}/{self.key.issue}: {self.reason}"


@dataclass(frozen=True, slots=True)
class StoreInvalid:
    key: CanvasKey
    error: CanvasError

    @override
    def __str__(self) -> str:
        return f"canvas {self.key.name} of {self.key.project}/{self.key.issue}: {self.error}"


type StoreError = StoreUnavailable | StoreRefused | StoreInvalid
