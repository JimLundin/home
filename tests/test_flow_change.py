from pathlib import Path

from ordered import FrozenList

from home.core.clock import UnixSecs
from home.core.flow.change import (
    EditChange,
    EditNew,
    edit_key,
    message,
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
from home.core.issue.model import (
    Add,
    Bool,
    Check,
    Checklist,
    Item,
    Move,
    NewIssue,
    NoteChange,
    Part,
    Remove,
    SetField,
    Text,
    Texts,
    Title,
)
from home.core.issue.model import Body as BodyChange
from home.core.issue_ids import IssueId, IssueKey

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7w85je")

TASK = IssueId("0tm7zx0d")

SECONDS = UnixSecs(1_795_348_800)

ITEM = Item(0, None)


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def changing(*changes: SetField | Title | Move) -> EditChange:
    return EditChange(PROJECT, TASK, FrozenList(changes))


def opened(*fields: tuple[str, Text]) -> EditNew:
    return EditNew(
        TASK, NewIssue(PROJECT, "task", " Write it ", FrozenList(fields))
    )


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
    assert edit_key(opened()) == IssueKey(PROJECT, TASK)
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


def test_an_edit_is_committed_with_a_message_of_what_it_did() -> None:
    assert message(opened()) == f"Open issue {TASK}: Write it"
    assert message(
        changing(Move(Part.STATUS, "ready", "", signed_off=False))
    ) == (f"Move issue {TASK} to ready")
    assert message(changing(SetField("priority", Text("high")))) == (
        f"Set the priority of issue {TASK} to high"
    )
    assert message(changing(Title(" New "))) == f"Retitle issue {TASK}: New"
    assert message(changing(Title("A"), Title("B"))) == f"Change issue {TASK}"
    assert message(changing()) == f"Change issue {TASK}"


def test_a_single_body_note_or_checklist_change_has_its_own_message() -> None:
    def only(change: BodyChange | NoteChange | Checklist) -> str:
        return message(EditChange(PROJECT, TASK, FrozenList((change,))))

    assert only(BodyChange("x")) == f"Describe issue {TASK} anew"
    assert only(NoteChange("x")) == f"Note on issue {TASK}"
    assert only(Checklist(Add("x"))) == f"Add an item to issue {TASK}"
    assert only(Checklist(Check(ITEM, done=True))) == (
        f"Check off an item of issue {TASK}"
    )
    assert only(Checklist(Check(ITEM, done=False))) == (
        f"Uncheck an item of issue {TASK}"
    )
    assert only(Checklist(Remove(ITEM))) == f"Remove an item from issue {TASK}"


def test_a_project_opens_in_its_idle_status() -> None:
    assert opening(flow(), PROJECT) == "open"
