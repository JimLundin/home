from dataclasses import dataclass
from typing import Protocol
lazy from collections.abc import Callable, Sequence

from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasEntry,
    CanvasFile,
    CanvasKey,
    CanvasName,
    ProseBlock,
    ProseText,
    canvas_entry_of,
    canvas_name,
    canvas_new,
)
from home.core.canvas.stray import Broken, Held, Stray, StrayReason
from home.core.clock import UnixMillis
from home.core.ids import ProjectId
from home.core.issue_ids import IssueId, IssueKey
from home.core.store import StoreInvalid, StoreUnavailable, Wrote

ALPHA = ProjectId("000001")

BETA = ProjectId("000002")


class CanvasStore(Protocol):
    def canvases_all(self) -> Held[CanvasKey] | StoreUnavailable: ...

    def canvases(
        self, issue: IssueKey
    ) -> Held[CanvasEntry | Broken] | StoreUnavailable: ...

    def canvas(
        self, key: CanvasKey
    ) -> CanvasFile | StoreInvalid | StoreUnavailable | None: ...

    def put_canvas(
        self, key: CanvasKey, file: CanvasFile
    ) -> Wrote | StoreUnavailable: ...


@dataclass(frozen=True, slots=True)
class Unnamed:
    project: ProjectId
    issue: IssueId


@dataclass(frozen=True, slots=True)
class Folder:
    project: ProjectId
    issue: IssueId


@dataclass(frozen=True, slots=True)
class NotAnIssue:
    project: ProjectId


type Plant = Unnamed | Folder | NotAnIssue

type Seen[T] = tuple[FrozenList[T], FrozenList[tuple[str, StrayReason]]]


def key(project: ProjectId, issue: IssueId, name: str) -> CanvasKey:
    named = canvas_name(name)
    assert isinstance(named, CanvasName)
    return CanvasKey(project, issue, named)


def file(written: int, text: str) -> CanvasFile:
    canvas = canvas_new(
        f"The {text} canvas", (ProseBlock(prose=ProseText(text=text)),)
    )
    assert isinstance(canvas, Canvas)
    return CanvasFile(
        written=UnixMillis(written), by=f"host·{text}", canvas=canvas
    )


def seen[T](held: Held[T] | StoreUnavailable) -> Seen[T]:
    assert not isinstance(held, StoreUnavailable)
    return held.canvases, FrozenList(
        sorted((stray.place, stray.reason) for stray in held.strays)
    )


def want[T](canvases: Sequence[T], strays: Sequence[Stray | None]) -> Seen[T]:
    return FrozenList(canvases), FrozenList(
        sorted(
            (stray.place, stray.reason) for stray in strays if stray is not None
        )
    )


def listed(
    held: Held[CanvasEntry | Broken] | StoreUnavailable,
) -> Held[CanvasEntry | CanvasName] | StoreUnavailable:
    if isinstance(held, StoreUnavailable):
        return held
    return Held(
        FrozenList(
            kept.name if isinstance(kept, Broken) else kept
            for kept in held.canvases
        ),
        held.strays,
    )


def keeps(store: CanvasStore, one: IssueId, two: IssueId) -> None:
    design = key(ALPHA, one, "design")
    plan = key(ALPHA, one, "a-plan")
    other = key(ALPHA, two, "design")
    elsewhere = key(BETA, one, "design")
    assert store.canvas(design) is None
    first = file(1, "first")
    assert isinstance(store.put_canvas(design, first), Wrote)
    assert store.canvas(design) == first
    second = file(2, "second")
    _ = store.put_canvas(design, second)
    assert store.canvas(design) == second
    third = file(3, "third")
    _ = store.put_canvas(plan, third)
    _ = store.put_canvas(other, file(4, "fourth"))
    _ = store.put_canvas(elsewhere, file(5, "fifth"))
    assert seen(listed(store.canvases(IssueKey(ALPHA, one)))) == want(
        [
            canvas_entry_of(plan.name, third),
            canvas_entry_of(design.name, second),
        ],
        [],
    )
    assert store.canvas(key(BETA, two, "design")) is None
    assert seen(store.canvases_all()) == want(
        [plan, design, other, elsewhere], []
    )


def reports_strays(
    store: CanvasStore,
    one: IssueId,
    two: IssueId,
    spoil: Callable[[CanvasKey], None],
    plant: Callable[[Plant], Stray | None],
) -> None:
    design = key(ALPHA, one, "design")
    plan = key(ALPHA, one, "a-plan")
    broken = key(ALPHA, one, "broken")
    spoil(broken)
    unnamed = plant(Unnamed(ALPHA, one))
    folder = plant(Folder(ALPHA, one))
    unissued = plant(NotAnIssue(ALPHA))
    third = file(3, "third")
    second = file(2, "second")
    assert seen(listed(store.canvases(IssueKey(ALPHA, one)))) == want(
        [
            canvas_entry_of(plan.name, third),
            broken.name,
            canvas_entry_of(design.name, second),
        ],
        [unnamed, folder],
    )
    assert seen(store.canvases_all()) == want(
        [
            plan,
            broken,
            design,
            key(ALPHA, two, "design"),
            key(BETA, one, "design"),
        ],
        [unnamed, folder, unissued],
    )
    gone = store.canvas(broken)
    assert isinstance(gone, StoreInvalid)
    assert gone.key == broken
    mended = file(6, "mended")
    _ = store.put_canvas(broken, mended)
    assert seen(listed(store.canvases(IssueKey(ALPHA, one)))) == want(
        [
            canvas_entry_of(plan.name, third),
            canvas_entry_of(broken.name, mended),
            canvas_entry_of(design.name, second),
        ],
        [unnamed, folder],
    )
    assert store.canvas(broken) == mended


def contract(
    store: CanvasStore,
    issues: tuple[IssueId, IssueId],
    spoil: Callable[[CanvasKey], None],
    plant: Callable[[Plant], Stray | None],
) -> None:
    one, two = issues
    keeps(store, one, two)
    reports_strays(store, one, two, spoil, plant)
