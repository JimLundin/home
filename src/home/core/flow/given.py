from dataclasses import dataclass
from typing import TYPE_CHECKING
lazy from collections.abc import Mapping

lazy from ordered import FrozenList

from home.core.issue.observation import Observation
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
lazy from home.core.canvas.stray import Held
lazy from home.core.ids import ProjectId

if TYPE_CHECKING:
    from home.core.canvas.root import CanvasFile, CanvasKey, CanvasName
    from home.core.milestone.root import Kept, Record


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str


@dataclass(frozen=True, slots=True)
class SourceStdin:
    pass


type Source = SourceFile | SourceStdin


@dataclass(frozen=True, slots=True)
class Wanted:
    project: ProjectId
    issue: IssueId
    name: CanvasName | None


@dataclass(frozen=True, slots=True)
class NeedRead:
    source: Source


@dataclass(frozen=True, slots=True)
class NeedCanvases:
    wanted: Wanted


@dataclass(frozen=True, slots=True)
class NeedCheck:
    pass


@dataclass(frozen=True, slots=True)
class NeedMilestones:
    project: ProjectId


type Need = NeedRead | NeedCanvases | NeedCheck | NeedMilestones


@dataclass(frozen=True, slots=True)
class Fetched:
    key: CanvasKey
    got: CanvasFile | Refused | None


@dataclass(frozen=True, slots=True)
class Listed:
    project: ProjectId
    listing: FrozenList[Observation] | Refused


@dataclass(frozen=True, slots=True)
class Checked:
    canvases: Held[Fetched] | Refused
    unavailable: FrozenList[str]
    listings: FrozenList[Listed]
    milestones: FrozenList[Kept]


@dataclass(frozen=True, slots=True)
class GivenText:
    text: str | Refused


@dataclass(frozen=True, slots=True)
class GivenCanvases:
    held: Held[Fetched] | Refused


@dataclass(frozen=True, slots=True)
class GivenCheck:
    checked: Checked


@dataclass(frozen=True, slots=True)
class GivenMilestones:
    milestones: FrozenList[Record] | Refused


type Given = GivenText | GivenCanvases | GivenCheck | GivenMilestones

type Resolved = Mapping[IssueKey, Observation | Refused]
