from dataclasses import dataclass, field, replace
from itertools import starmap

from ordered import FrozenList, FrozenOrderedDict

from home.core.canvas.root import (
    CanvasEntry,
    CanvasError,
    CanvasFile,
    CanvasKey,
    CanvasName,
    canvas_entry_of,
)
from home.core.canvas.stray import Broken, Held, Stray
from home.core.ids import ProjectId, slug_new
from home.core.issue_ids import IssueId, IssueKey
from home.core.milestone.root import Milestone, Record
from home.core.store import StoreInvalid, StoreUnavailable, Wrote

type Kept = CanvasFile | CanvasError

type Slot = tuple[ProjectId, IssueId]


def _name_of(entry: tuple[CanvasName, Kept]) -> CanvasName:
    name, _ = entry
    return name


def _slot_of(entry: tuple[Slot, Drawer]) -> Slot:
    slot, _ = entry
    return slot


@dataclass(frozen=True, slots=True)
class Drawer:
    canvases: FrozenOrderedDict[CanvasName, Kept] = field(
        default_factory=FrozenOrderedDict[CanvasName, Kept]
    )
    strays: FrozenList[Stray] = field(default_factory=FrozenList[Stray])

    def listed(self) -> Held[CanvasEntry | Broken]:
        return Held(
            FrozenList(
                canvas_entry_of(name, kept)
                if isinstance(kept, CanvasFile)
                else Broken(name, kept)
                for name, kept in self.canvases.items()
            ),
            self.strays,
        )

    def with_canvas(self, name: CanvasName, kept: Kept) -> Drawer:
        return replace(
            self,
            canvases=FrozenOrderedDict(
                sorted({**self.canvases, name: kept}.items(), key=_name_of)
            ),
        )

    def with_stray(self, stray: Stray) -> Drawer:
        return replace(self, strays=FrozenList((*self.strays, stray)))


@dataclass(frozen=True, slots=True)
class Memory:
    issues: dict[Slot, Drawer] = field(default_factory=dict[Slot, Drawer])
    strays: list[Stray] = field(default_factory=list[Stray])
    held: dict[ProjectId, dict[str, Milestone]] = field(
        default_factory=dict[ProjectId, dict[str, Milestone]]
    )

    def _drawer(self, project: ProjectId, issue: IssueId) -> Drawer:
        return self.issues.get((project, issue), Drawer())

    def keep(self, key: CanvasKey, kept: Kept) -> None:
        drawer = self._drawer(key.project, key.issue)
        self.issues.update({
            (key.project, key.issue): drawer.with_canvas(key.name, kept)
        })

    def stray(
        self, project: ProjectId, under: IssueId | None, stray: Stray
    ) -> None:
        if under is None:
            self.strays.append(stray)
            return
        drawer = self._drawer(project, under)
        self.issues.update({(project, under): drawer.with_stray(stray)})

    def canvases_all(self) -> Held[CanvasKey]:
        slots = sorted(self.issues.items(), key=_slot_of)
        return Held(
            FrozenList(
                CanvasKey(project, issue, name)
                for (project, issue), drawer in slots
                for name in drawer.canvases
            ),
            FrozenList((
                *(stray for _, drawer in slots for stray in drawer.strays),
                *self.strays,
            )),
        )

    def canvases(self, issue: IssueKey) -> Held[CanvasEntry | Broken]:
        return self._drawer(issue.project, issue.id).listed()

    def canvas(
        self, key: CanvasKey
    ) -> CanvasFile | StoreInvalid | StoreUnavailable | None:
        kept = self._drawer(key.project, key.issue).canvases.get(key.name)
        if kept is None or isinstance(kept, CanvasFile):
            return kept
        return StoreInvalid(key, kept)

    def put_canvas(self, key: CanvasKey, file: CanvasFile) -> Wrote:
        self.keep(key, file)
        return Wrote()

    def milestones(self, project: ProjectId) -> FrozenList[Record]:
        return FrozenList(
            starmap(Record, sorted(self.held.get(project, {}).items()))
        )

    def open_milestone(
        self, project: ProjectId, milestone: Milestone
    ) -> Record:
        milestones = self.held.setdefault(project, {})
        key = slug_new(len(milestones) + 1).text
        milestones.update({key: milestone})
        return Record(key, milestone)

    def save_milestone(
        self, project: ProjectId, record: Record
    ) -> Wrote | StoreUnavailable:
        milestones = self.held.get(project, {})
        if record.key not in milestones:
            return StoreUnavailable(f"no milestone {record.key} to save")
        milestones.update({record.key: record.milestone})
        return Wrote()
