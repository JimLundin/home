lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.canvas.rules import LongLabel, Twice
from home.core.canvas.statechart import (
    OffPath,
    PathStart,
    State,
    Statechart,
    Transition,
    UnknownFrom,
    UnknownStart,
    UnknownTo,
)

OPEN = State(id="open", label="Open")

SHUT = State(id="shut", label="Shut: for good", marked="never reopened")


def _transition(source: str, target: str, event: str = "go") -> Transition:
    return Transition(from_=source, to=target, event=event)


def _chart(
    transitions: Sequence[Transition],
    path: Sequence[str] = (),
    start: str = "open",
    states: Sequence[State] = (OPEN, SHUT),
) -> Statechart:
    return Statechart(
        states=FrozenList(states),
        start=start,
        transitions=FrozenList(transitions),
        path=FrozenList(path),
    )


def test_a_statechart_whose_names_all_resolve_passes() -> None:
    chart = _chart((_transition("open", "shut"),), ("open", "shut"))
    assert chart.check() is None


def test_a_state_named_twice_is_refused() -> None:
    assert _chart((), states=(OPEN, OPEN)).check() == Twice("state", "open")


def test_a_long_label_marker_or_event_is_refused() -> None:
    long = "one two three four five six seven eight nine"
    marked = State(id="a", label="A", marked=long)
    assert _chart((), start="a", states=(marked,)).check() == LongLabel(long)
    event = _chart((_transition("open", "shut", long),))
    assert event.check() == LongLabel(long)


def test_an_unknown_start_is_refused() -> None:
    refused = _chart((), start="gone").check()
    assert refused == UnknownStart("gone")
    assert (
        str(refused)
        == "the statechart starts at `gone`, which isn't a state: add the state or change `start`"
    )


def test_a_transition_from_or_to_an_unknown_state_is_refused() -> None:
    from_ = _chart((_transition("gone", "shut"),)).check()
    to = _chart((_transition("open", "gone"),)).check()
    assert from_ == UnknownFrom("gone")
    assert to == UnknownTo("gone")
    assert (
        str(from_)
        == "a transition comes from `gone`, which isn't a state: add the state or change the transition"
    )
    assert (
        str(to)
        == "a transition goes to `gone`, which isn't a state: add the state or change the transition"
    )


def test_a_path_that_does_not_begin_at_the_start_is_refused() -> None:
    refused = _chart((_transition("open", "shut"),), ("shut",)).check()
    assert refused == PathStart("open", "shut")
    assert (
        str(refused)
        == "the path begins at `shut`, but the statechart starts at `open`: begin the path with `open`"
    )


def test_a_path_step_no_transition_takes_is_refused() -> None:
    refused = _chart((), ("open", "shut")).check()
    assert refused == OffPath("open", "shut")
    assert (
        str(refused)
        == "the path goes from `open` to `shut`, but no transition does: add that transition or change the path"
    )


def test_a_statechart_is_marked_down_as_a_state_diagram() -> None:
    chart = _chart(
        (_transition("open", "shut", "close: now"),), ("open", "shut")
    )
    assert chart.mermaid() == (
        '```mermaid\nstateDiagram-v2\n    state "Open" as s0\n    state "Shut: for good" as s1\n'
        "    [*] --> s0\n    s0 --> s1 : close#58; now\n"
        "    note right of s1 : never reopened\n"
        "    classDef marked fill:#fde68a,stroke:#b45309\n    class s1 marked\n"
        "    classDef path stroke:#2563eb,stroke-width:3px\n    class s0,s1 path\n```\n"
    )


def test_a_statechart_without_marks_or_path_has_no_styles() -> None:
    chart = _chart((_transition("open", "open"),), states=(OPEN,))
    assert chart.mermaid() == (
        '```mermaid\nstateDiagram-v2\n    state "Open" as s0\n    [*] --> s0\n    s0 --> s0 : go\n```\n'
    )


def test_a_path_is_written_only_when_it_is_not_empty() -> None:
    assert '"path"' not in _chart(()).model_dump_json()
    assert '"path":["open"]' in _chart((), ("open",)).model_dump_json()
    assert (
        _chart((_transition("open", "shut"),)).model_dump_json()
        == '{"states":[{"id":"open","label":"Open"},{"id":"shut","label":"Shut: for good","marked":"never reopened"}],"start":"open","transitions":[{"from":"open","to":"shut","event":"go"}]}'
    )


def test_an_unchecked_statechart_is_marked_down_from_the_first_state() -> None:
    drawn = _chart((), start="gone").mermaid()
    assert "[*] --> s0" in drawn
    assert drawn.startswith("```mermaid\nstateDiagram-v2\n")


def test_a_path_revisiting_a_state_lists_it_once() -> None:
    chart = _chart(
        (_transition("open", "shut"), _transition("shut", "open")),
        ("open", "shut", "open"),
    )
    assert chart.check() is None
    assert "class s0,s1 path" in chart.mermaid()
