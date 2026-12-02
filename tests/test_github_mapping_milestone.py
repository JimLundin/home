from dataclasses import replace
from typing import TYPE_CHECKING

from ordered import FrozenList

from home.core.github.mapping.milestone import (
    WantedCleared,
    WantedKept,
    WantedSet,
    wanted_of,
    wanted_write,
)
from home.core.issue.model import Bool, Issue, Text, Texts, issue_text
from home.core.issue.native import Milestone
from tests.github_mapping import editable, read, record, with_native

if TYPE_CHECKING:
    from home.core.github.native import Here, Record


def observed(milestone: str | None, kind: str, parent: Here | None) -> Issue:
    held: Record = with_native(
        record("Words"),
        labels=FrozenList([f"work/kind/{kind}"]),
        milestone=milestone,
    )
    return editable(read(replace(held, parent=parent)))


def test_a_spec_reads_its_native_milestone_as_its_milestone() -> None:
    spec = observed("3. Owned playable slice", "spec", None)
    assert issue_text(spec, "milestone") == "3. Owned playable slice"


def test_an_issue_without_a_native_milestone_names_none() -> None:
    assert issue_text(observed(None, "spec", None), "milestone") is None


def test_a_standalone_task_reads_its_native_milestone() -> None:
    assert issue_text(observed("Beta", "task", None), "milestone") == "Beta"


def test_a_title_is_a_wanted_milestone_and_other_values_are_not() -> None:
    assert wanted_of(Text("  Beta ")) == WantedSet("Beta")
    assert wanted_of(Text(" \t")) == WantedCleared()
    assert wanted_of(Text("")) == WantedCleared()
    assert wanted_of(Texts(FrozenList(["Beta"]))) is None
    assert wanted_of(Bool(flag=True)) is None


def test_a_wanted_milestone_plans_a_native_write_only_when_it_changes() -> None:
    assert wanted_write(WantedKept(), "Alpha") is None
    assert wanted_write(WantedSet("Beta"), None) == Milestone(None, "Beta")
    assert wanted_write(WantedSet("Beta"), "Alpha") == Milestone(
        "Alpha", "Beta"
    )
    assert wanted_write(WantedSet("Alpha"), "Alpha") is None
    assert wanted_write(WantedCleared(), "Alpha") == Milestone("Alpha", None)
    assert wanted_write(WantedCleared(), None) is None
