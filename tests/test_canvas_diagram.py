lazy from collections.abc import Sequence

from ordered import FrozenList
from pydantic import ValidationError

from home.core.canvas.diagram import (
    Alone,
    Crowded,
    Dangling,
    Diagram,
    Early,
    Edge,
    Group,
    Node,
    Skipped,
    Ungrouped,
)
from home.core.canvas.rules import LongLabel, Twice


def _node(name: str, step: int = 1, group: str | None = None) -> Node:
    return Node(id=name, label=name.upper(), group=group, step=step)


def _edge(
    source: str, target: str, step: int = 1, label: str | None = None
) -> Edge:
    return Edge(from_=source, to=target, label=label, step=step)


def _diagram(
    nodes: Sequence[Node],
    edges: Sequence[Edge] = (),
    groups: Sequence[Group] = (),
) -> Diagram:
    return Diagram(
        nodes=FrozenList(nodes),
        edges=FrozenList(edges),
        groups=FrozenList(groups),
    )


def test_a_connected_diagram_of_few_nodes_passes() -> None:
    diagram = _diagram(
        (_node("a"), _node("b", 2)), (_edge("a", "a"), _edge("a", "b", 2))
    )
    assert diagram.check() is None


def test_a_node_or_group_id_used_twice_is_refused() -> None:
    assert _diagram((_node("a"), _node("a"))).check() == Twice("node", "a")
    groups = (Group(id="g", label="G"), Group(id="g", label="H"))
    assert _diagram((), groups=groups).check() == Twice("group", "g")


def test_an_edge_to_a_missing_node_is_refused_naming_it() -> None:
    from_ = _diagram((_node("b"),), (_edge("a", "b"),)).check()
    to = _diagram((_node("a"),), (_edge("a", "b"),)).check()
    assert from_ == Dangling("a", "b", "a")
    assert to == Dangling("a", "b", "b")
    assert (
        str(to)
        == "an edge runs from `a` to `b`, but the diagram has no node `b`: add the node or drop the edge"
    )


def test_a_node_in_a_missing_group_is_refused() -> None:
    refused = _diagram((_node("a", group="g"),), (_edge("a", "a"),)).check()
    assert refused == Ungrouped("a", "g")
    assert (
        str(refused)
        == "node `a` is in group `g`, but the diagram has no group `g`: add the group or take the node out of it"
    )


def test_a_label_over_eight_words_is_refused_in_a_node_edge_or_group() -> None:
    long = "one two three four five six seven eight nine"
    node = Node(id="a", label=long, step=1)
    assert _diagram((node,), (_edge("a", "a"),)).check() == LongLabel(long)
    edge = _edge("a", "a", label=long)
    assert _diagram((_node("a"),), (edge,)).check() == LongLabel(long)
    group = Group(id="g", label=long)
    refused = _diagram((_node("a", group="g"),), (_edge("a", "a"),), (group,))
    assert refused.check() == LongLabel(long)


def test_an_edge_before_its_node_is_refused() -> None:
    refused = _diagram((_node("a", 2),), (_edge("a", "a", 1),)).check()
    assert refused == Early("a", "a", 1, "a", 2)
    assert (
        str(refused)
        == "the edge from `a` to `a` comes at step 1, before node `a` at step 2: move the edge to step 2 or later"
    )


def test_a_step_showing_more_than_six_nodes_is_refused() -> None:
    names = ("a", "b", "c", "d", "e", "f", "g")
    nodes = tuple(_node(name) for name in names)
    edges = tuple(_edge(name, name) for name in names)
    refused = _diagram(nodes, edges).check()
    assert refused == Crowded(1, 7)
    assert (
        str(refused)
        == "step 1 of a diagram shows 7 nodes, over 6: split it into steps or diagrams"
    )


def test_six_nodes_in_a_step_pass() -> None:
    names = ("a", "b", "c", "d", "e", "f")
    nodes = tuple(_node(name) for name in names)
    edges = tuple(_edge(name, name) for name in names)
    assert _diagram(nodes, edges).check() is None


def test_a_skipped_step_is_refused() -> None:
    refused = _diagram(
        (_node("a", 1), _node("b", 3)), (_edge("a", "a"), _edge("b", "b", 3))
    ).check()
    assert refused == Skipped(2)
    assert (
        str(refused)
        == "a diagram skips step 2: number its steps from 1 with no gap"
    )


def test_a_first_step_above_one_is_a_skipped_step() -> None:
    refused = _diagram((_node("a", 2),), (_edge("a", "a", 2),)).check()
    assert refused == Skipped(1)


def test_a_node_without_an_edge_by_its_step_is_refused() -> None:
    refused = _diagram((_node("a"), _node("b")), (_edge("a", "a"),)).check()
    assert refused == Alone("b", 1)
    assert (
        str(refused)
        == "node `b` stands alone at step 1: bring the node in with the edge that connects it"
    )


def test_an_empty_diagram_passes() -> None:
    assert _diagram(()).check() is None


def test_step_zero_is_refused_when_decoding() -> None:
    refused = None
    try:
        _ = Node.model_validate_json(
            '{"id": "a", "label": "A", "step": 0}', strict=True
        )
    except ValidationError as error:
        refused = str(error)
    assert refused is not None
    assert "a diagram has a step 0: number its steps from 1" in refused


def test_a_diagram_is_decoded_and_written_with_edges_named_from() -> None:
    text = '{"nodes":[{"id":"a","label":"A","step":1}],"edges":[{"from":"a","to":"a","step":1}],"groups":[]}'
    diagram = Diagram.model_validate_json(text, strict=True)
    assert diagram.edges == FrozenList((_edge("a", "a"),))
    assert diagram.model_dump_json() == text


def test_groups_default_to_none_when_decoding() -> None:
    text = '{"nodes":[],"edges":[]}'
    assert Diagram.model_validate_json(text, strict=True) == _diagram(())


def test_a_diagram_is_marked_down_as_one_flowchart_per_step() -> None:
    diagram = _diagram(
        (_node("a", 1, "g"), _node("b", 2), _node("c", 2, "h")),
        (_edge("a", "a"), _edge("a", "b", 2, 'say "hi"'), _edge("b", "z", 2)),
        (Group(id="g", label="G"), Group(id="h", label="H")),
    )
    assert diagram.mermaid() == (
        '```mermaid\nflowchart LR\n    subgraph g0["G"]\n        n0["A"]\n    end\n    n0 --> n0\n```\n\n'
        '```mermaid\nflowchart LR\n    n1["B"]\n    subgraph g0["G"]\n        n0["A"]\n    end\n'
        '    subgraph g1["H"]\n        n2["C"]\n    end\n    n0 --> n0\n    n0 -->|"say #quot;hi#quot;"| n1\n```\n'
    )
