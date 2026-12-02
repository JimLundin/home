from pathlib import Path

from ordered import FrozenList

from home.core.clock import UnixSecs
from home.core.flow.change import (
    DRAFT,
    EditChange,
    EditNew,
    edit_key,
    names_milestone,
    normalized,
    relates_hierarchy,
    said,
    stamp,
)
from home.core.flow.role import opening
from home.core.flow.root import load
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.model import Bool, NewIssue, SetField, Text, Texts, Title
from home.core.issue_ids import IssueId, IssueKey

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7w85je")

TASK = IssueId("24")

SECONDS = UnixSecs(1_795_348_800)


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def changing(*changes: SetField | Title) -> EditChange:
    return EditChange(PROJECT, TASK, FrozenList(changes))


def opened(*fields: tuple[str, Text]) -> EditNew:
    return EditNew(NewIssue(PROJECT, "task", " Write it ", FrozenList(fields)))


def test_a_stamp_is_the_iso_time_of_the_seconds() -> None:
    assert stamp(SECONDS) == "2026-11-22T12:00:00Z"
    assert stamp(UnixSecs(0)) == "1970-01-01T00:00:00Z"
    assert stamp(UnixSecs(86_399)) == "1970-01-01T23:59:59Z"


def test_a_value_is_said_as_its_text() -> None:
    assert said(Text("high")) == "high"
    assert said(Texts(FrozenList(("a", "b")))) == "a,b"
    assert said(Bool(flag=True)) == "true"
    assert said(Bool(flag=False)) == "false"


def test_a_value_is_normalized_by_trimming_white_space_only() -> None:
    assert normalized(Text(" high\u00a0")) == Text("high")
    assert normalized(Texts(FrozenList((" a ", " ", "", "b")))) == Texts(
        FrozenList(("a", "b"))
    )
    assert normalized(Bool(flag=True)) == Bool(flag=True)
    assert normalized(Text("\x1fkept\x1f")) == Text("\x1fkept\x1f")


def test_an_edit_names_its_issue() -> None:
    assert edit_key(opened()) == IssueKey(PROJECT, DRAFT)
    assert edit_key(changing()) == IssueKey(PROJECT, TASK)


def test_an_edit_names_a_milestone_when_it_sets_one() -> None:
    assert names_milestone(changing(SetField("milestone", Text("Beta"))))
    assert names_milestone(opened(("milestone", Text("Beta"))))
    assert not names_milestone(changing(SetField("priority", Text("high"))))
    assert not names_milestone(changing(Title("T")))
    assert not names_milestone(opened())


def test_an_edit_relates_hierarchy_when_it_sets_a_hierarchy_relation() -> None:
    assert relates_hierarchy(changing(SetField("parent", Text("x"))), flow())
    assert relates_hierarchy(opened(("parent", Text("x"))), flow())
    assert not relates_hierarchy(
        changing(SetField("blocked_by", Text("x"))), flow()
    )
    assert not relates_hierarchy(changing(Title("T")), flow())


def test_a_project_opens_in_its_idle_status() -> None:
    assert opening(flow(), PROJECT) == "open"
