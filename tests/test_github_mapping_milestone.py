from dataclasses import replace

from ordered import FrozenList

from home.core.github.mapping.milestone import (
    WantedCleared,
    WantedKept,
    WantedSet,
    following,
    wanted_of,
    wanted_write,
)
from home.core.github.native import Here, Record
from home.core.issue.model import Bool, Issue, Text, Texts, issue_text
from home.core.issue.native import Milestone
from tests.github_mapping import (
    configured,
    editable,
    flow_of,
    read,
    record,
    with_native,
)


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


def test_a_spec_s_task_follows_its_spec_and_reads_no_milestone_of_its_own() -> (
    None
):
    task = observed("Beta", "task", Here(40))
    assert issue_text(task, "milestone") is None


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


def test_following_a_spec_sets_or_clears_the_native_milestone() -> None:
    config = configured(flow_of())
    native = with_native(record(), milestone="Alpha").native
    assert following(config, native, "Beta") == Milestone("Alpha", "Beta")
    assert following(config, native, None) == Milestone("Alpha", None)
    assert following(config, native, "Alpha") is None


def test_following_needs_a_milestone_field_in_the_flow() -> None:
    config = configured(flow_of())
    bare = replace(
        config,
        fields=FrozenList(
            mapping for mapping in config.fields if mapping.name != "milestone"
        ),
    )
    native = with_native(record(), milestone="Alpha").native
    assert following(bare, native, "Beta") is None
