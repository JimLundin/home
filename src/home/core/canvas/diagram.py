from dataclasses import dataclass
from typing import Annotated, override

from ordered import FrozenList
from pydantic import AfterValidator, BaseModel, Field, WithJsonSchema
from pydantic_core import PydanticCustomError

from home.core.canvas.rules import LongLabel, Twice, distinct, quoted, short
lazy from home.core.canvas.wire import Listed

MOST_NODES = 6


def _counted(step: int) -> int:
    if step == 0:
        msg = "step_zero"
        raise PydanticCustomError(
            msg, "a diagram has a step 0: number its steps from 1"
        )
    return step


type Step = Annotated[
    int,
    Field(ge=0, le=255),
    AfterValidator(_counted),
    WithJsonSchema({
        "type": "integer",
        "format": "uint8",
        "minimum": 1,
        "maximum": 255,
    }),
]


def _is_none(value: object) -> bool:
    return value is None


class Node(BaseModel, frozen=True, extra="forbid"):
    id: str
    label: str
    group: str | None = Field(default=None, exclude_if=_is_none)
    step: Step


class Edge(
    BaseModel,
    frozen=True,
    extra="forbid",
    validate_by_name=True,
    serialize_by_alias=True,
):
    from_: str = Field(validation_alias="from", serialization_alias="from")
    to: str
    label: str | None = Field(default=None, exclude_if=_is_none)
    step: Step


class Group(BaseModel, frozen=True, extra="forbid"):
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class Crowded:
    step: int
    nodes: int

    @override
    def __str__(self) -> str:
        return f"step {self.step} of a diagram shows {self.nodes} nodes, over {MOST_NODES}: split it into steps or diagrams"


@dataclass(frozen=True, slots=True)
class Dangling:
    from_: str
    to: str
    missing: str

    @override
    def __str__(self) -> str:
        return f"an edge runs from `{self.from_}` to `{self.to}`, but the diagram has no node `{self.missing}`: add the node or drop the edge"


@dataclass(frozen=True, slots=True)
class Ungrouped:
    node: str
    group: str

    @override
    def __str__(self) -> str:
        return f"node `{self.node}` is in group `{self.group}`, but the diagram has no group `{self.group}`: add the group or take the node out of it"


@dataclass(frozen=True, slots=True)
class Early:
    from_: str
    to: str
    step: int
    node: str
    shown: int

    @override
    def __str__(self) -> str:
        return f"the edge from `{self.from_}` to `{self.to}` comes at step {self.step}, before node `{self.node}` at step {self.shown}: move the edge to step {self.shown} or later"


@dataclass(frozen=True, slots=True)
class Skipped:
    step: int

    @override
    def __str__(self) -> str:
        return f"a diagram skips step {self.step}: number its steps from 1 with no gap"


@dataclass(frozen=True, slots=True)
class Alone:
    node: str
    step: int

    @override
    def __str__(self) -> str:
        return f"node `{self.node}` stands alone at step {self.step}: bring the node in with the edge that connects it"


type DiagramError = Crowded | Dangling | Ungrouped | Early | Skipped | Alone


class Diagram(BaseModel, frozen=True, extra="forbid"):
    nodes: Listed[Node]
    edges: Listed[Edge]
    groups: Listed[Group] = Field(default_factory=FrozenList[Group])

    def check(self) -> Twice | LongLabel | DiagramError | None:
        return (
            distinct("node", [node.id for node in self.nodes])
            or distinct("group", [group.id for group in self.groups])
            or self._wired()
            or short(self._labels())
            or self._staged()
            or self._numbered()
            or self._connected()
        )

    def mermaid(self) -> str:
        return "\n".join(self._flowchart(step) for step in self._steps())

    def _labels(self) -> FrozenList[str]:
        return FrozenList([
            *(node.label for node in self.nodes),
            *(edge.label for edge in self.edges if edge.label is not None),
            *(group.label for group in self.groups),
        ])

    def _has(self, name: str) -> bool:
        return any(node.id == name for node in self.nodes)

    def _steps(self) -> FrozenList[int]:
        return FrozenList(
            sorted(
                dict.fromkeys([
                    *(node.step for node in self.nodes),
                    *(edge.step for edge in self.edges),
                ])
            )
        )

    def _shown(self, step: int) -> FrozenList[tuple[int, Node]]:
        return FrozenList(
            (at, node)
            for at, node in enumerate(self.nodes)
            if node.step <= step
        )

    def _index(self, name: str, step: int) -> int | None:
        return next(
            (at for at, node in self._shown(step) if node.id == name), None
        )

    def _numbered(self) -> Skipped | None:
        steps = self._steps()
        return next(
            (
                Skipped(step)
                for step in range(1, max(steps, default=0) + 1)
                if step not in steps
            ),
            None,
        )

    def _connected(self) -> Alone | None:
        return next(
            (
                Alone(node.id, node.step)
                for node in self.nodes
                if not any(
                    edge.step <= node.step and node.id in {edge.from_, edge.to}
                    for edge in self.edges
                )
            ),
            None,
        )

    def _wired(self) -> Dangling | Ungrouped | None:
        dangling = next(
            (
                Dangling(
                    edge.from_,
                    edge.to,
                    edge.to if self._has(edge.from_) else edge.from_,
                )
                for edge in self.edges
                if not self._has(edge.from_) or not self._has(edge.to)
            ),
            None,
        )
        return dangling or next(
            (
                Ungrouped(node.id, node.group)
                for node in self.nodes
                if node.group is not None
                and all(known.id != node.group for known in self.groups)
            ),
            None,
        )

    def _staged(self) -> Early | Crowded | None:
        early = next(
            (
                Early(edge.from_, edge.to, edge.step, node.id, node.step)
                for edge in self.edges
                for node in self.nodes
                if node.id in {edge.from_, edge.to} and node.step > edge.step
            ),
            None,
        )
        return early or next(
            (
                Crowded(step, len(self._shown(step)))
                for step in self._steps()
                if len(self._shown(step)) > MOST_NODES
            ),
            None,
        )

    def _flowchart(self, step: int) -> str:
        return "\n".join([
            "```mermaid\nflowchart LR",
            *self._loose(step),
            *(
                line
                for place, group in enumerate(self.groups)
                for line in self._subgraph(step, place, group)
            ),
            *self._arrows(step),
            "```\n",
        ])

    def _loose(self, step: int) -> FrozenList[str]:
        return FrozenList(
            f"    n{at}[{quoted(node.label)}]"
            for at, node in self._shown(step)
            if node.group is None
        )

    def _subgraph(self, step: int, place: int, group: Group) -> FrozenList[str]:
        inside = [
            f"        n{at}[{quoted(node.label)}]"
            for at, node in self._shown(step)
            if node.group == group.id
        ]
        if not inside:
            return FrozenList()
        return FrozenList([
            f"    subgraph g{place}[{quoted(group.label)}]",
            *inside,
            "    end",
        ])

    def _arrows(self, step: int) -> FrozenList[str]:
        return FrozenList(
            self._arrow(edge, source, target)
            for edge in self.edges
            if edge.step <= step
            if (source := self._index(edge.from_, step)) is not None
            if (target := self._index(edge.to, step)) is not None
        )

    @staticmethod
    def _arrow(edge: Edge, source: int, target: int) -> str:
        match edge.label:
            case None:
                return f"    n{source} --> n{target}"
            case label:
                return f"    n{source} -->|{quoted(label)}| n{target}"
