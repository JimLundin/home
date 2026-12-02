from dataclasses import replace

from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.change import (
    Change,
    Mutation,
    MutationBody,
    MutationChecklist,
    MutationMove,
    MutationNote,
    MutationRelate,
    MutationSet,
    MutationTitle,
)
from home.core.github.mapping.writes import opening, settling, writes
from home.core.ids import ProjectId
from home.core.issue.body import body_new
from home.core.issue.model import (
    Add,
    Bool,
    Check,
    Datum,
    Entry,
    Issue,
    Item,
    NoteEvent,
    Part,
    Remove,
    Text,
    Texts,
)
from home.core.issue.native import (
    AddLabel,
    Board,
    Body,
    Close,
    IssueWrite,
    Milestone,
    NativeIssue,
    RemoveLabel,
    Reopen,
    Title,
)
from home.core.issue.observation import observation_mapped
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from tests.github_mapping import HERE, configured, flow_of, record

FOOTER = '```project-data\nschema = 1\n\n[fields]\nbranch = "kept"\n```\n'


def planned(
    native: NativeIssue, *mutations: Mutation
) -> FrozenList[IssueWrite] | Refused:
    flow = flow_of()
    return writes(flow, configured(flow), native, FrozenList(mutations))


def refused(native: NativeIssue, *mutations: Mutation) -> str:
    result = planned(native, *mutations)
    assert isinstance(result, Refused)
    return result.reason


def boarded(**held: str) -> NativeIssue:
    return replace(
        record().native, board=FrozenOrderedDict(sorted(held.items()))
    )


def logged() -> MutationNote:
    return MutationNote(Entry(None, None, NoteEvent(), "moved"))


def body_written(result: FrozenList[IssueWrite] | Refused) -> str:
    assert isinstance(result, FrozenList)
    return "".join(write.to for write in result if isinstance(write, Body))


def test_a_stage_move_sets_the_board_s_stage_and_touches_nothing_else() -> None:
    native = boarded(Stage="shape")
    assert planned(
        native, MutationMove(Part.STAGE, "spec"), logged()
    ) == FrozenList([Board("Stage", "shape", "spec")])


def test_a_move_to_a_terminal_status_closes_the_issue_as_completed_and_sets_the_board_s_status() -> (
    None
):
    native = boarded(Status="active")
    assert planned(native, MutationMove(Part.STATUS, "done")) == FrozenList([
        Close("completed", None),
        Board("Status", "active", "done"),
    ])


def test_a_move_to_a_dropped_status_closes_the_issue_as_not_planned() -> None:
    assert planned(boarded(), MutationMove(Part.STATUS, "dropped")) == (
        FrozenList([
            Close("not_planned", None),
            Board("Status", None, "dropped"),
        ])
    )


def test_a_move_out_of_a_closed_state_reopens_the_issue() -> None:
    closed = replace(boarded(Status="done"), open=False, reason="completed")
    assert planned(closed, MutationMove(Part.STATUS, "active")) == FrozenList([
        Reopen("completed"),
        Board("Status", "done", "active"),
    ])


def test_a_stage_off_the_flow_plans_no_write() -> None:
    assert "someday" in refused(
        boarded(Stage="shape"), MutationMove(Part.STAGE, "someday")
    )


def test_a_status_off_the_flow_plans_no_write() -> None:
    assert (
        refused(boarded(), MutationMove(Part.STATUS, "limbo"))
        == 'no status is called "limbo"'
    )


def test_a_body_edit_replaces_the_human_text_and_keeps_the_project_data_footer() -> (
    None
):
    native = replace(record().native, body=f"Old words\n\n{FOOTER}")
    assert planned(native, MutationBody("New words")) == FrozenList([
        Body(native.body, f"New words\n\n{FOOTER}")
    ])


def test_setting_a_metadata_field_changes_only_its_footer_entry() -> None:
    native = replace(
        record().native,
        body='Words\n\n```project-data\nschema = 1\n\n[fields]\nmethod = "shape"\n```\n',
    )
    assert planned(native, MutationSet("branch", Text("edits"))) == FrozenList([
        Body(
            native.body,
            'Words\n\n```project-data\nschema = 1\n\n[fields]\nbranch = "edits"\nmethod = "shape"\n```\n',
        )
    ])


def test_clearing_a_metadata_field_removes_its_footer_entry() -> None:
    native = replace(record().native, body=f"Words\n\n{FOOTER}")
    assert planned(native, MutationSet("branch", Text(""))) == FrozenList([
        Body(
            native.body,
            "Words\n\n```project-data\nschema = 1\n\n[fields]\n```\n",
        )
    ])


def test_a_relation_or_a_lone_note_plans_no_issue_write() -> None:
    native = record().native
    relation = MutationRelate(
        "blocked_by",
        many=True,
        targets=FrozenList([IssueKey(HERE, IssueId("7"))]),
    )
    assert planned(native, relation) == FrozenList()
    assert planned(native, logged()) == FrozenList()


def test_a_title_edit_writes_only_a_changed_title() -> None:
    native = record().native
    assert planned(native, MutationTitle("New")) == FrozenList([
        Title("Edited in GitHub", "New")
    ])
    assert planned(native, MutationTitle("Edited in GitHub")) == FrozenList()


def test_the_labels_field_adds_and_removes_ordinary_labels_ignoring_case() -> (
    None
):
    native = record().native
    assert planned(
        native,
        MutationSet("labels", Texts(FrozenList(["customer report", "new"]))),
    ) == FrozenList([AddLabel("new")])
    assert planned(native, MutationSet("labels", Texts(FrozenList()))) == (
        FrozenList([RemoveLabel("Customer report")])
    )


def test_repeated_and_case_variant_wanted_labels_are_added_once() -> None:
    native = record().native
    assert planned(
        native,
        MutationSet(
            "labels",
            Texts(FrozenList(["customer report", "new", "New", "new"])),
        ),
    ) == FrozenList([AddLabel("new")])


def test_a_priority_off_the_board_options_is_refused() -> None:
    assert (
        refused(boarded(), MutationSet("priority", Text("huge")))
        == 'the board\'s Priority has no option "huge"'
    )


def test_a_priority_on_the_board_options_sets_the_board_field() -> None:
    assert planned(boarded(), MutationSet("priority", Text("high"))) == (
        FrozenList([Board("Priority", None, "high")])
    )


def test_a_field_with_no_mapping_is_refused() -> None:
    assert (
        refused(boarded(), MutationSet("nowhere", Text("x")))
        == "nowhere has no GitHub mapping"
    )


def test_the_creation_time_does_not_change() -> None:
    assert refused(boarded(), MutationSet("created", Text("now"))) == (
        "created is the issue's creation time on GitHub, which doesn't change"
    )


def test_a_value_of_the_wrong_shape_is_refused() -> None:
    assert refused(boarded(), MutationSet("priority", Bool(flag=True))) == (
        "priority doesn't take that value on GitHub"
    )


def test_a_milestone_is_set_by_title_and_cleared_by_blank() -> None:
    native = replace(record().native, milestone="v1")
    assert planned(
        native, MutationSet("milestone", Text(" v2 "))
    ) == FrozenList([Milestone("v1", "v2")])
    assert planned(native, MutationSet("milestone", Text(" "))) == FrozenList([
        Milestone("v1", None)
    ])
    assert refused(native, MutationSet("milestone", Bool(flag=True))) == (
        "milestone names a milestone by its title"
    )


def test_a_checklist_change_edits_the_body() -> None:
    native = record().native
    assert "- [ ] More" in body_written(
        planned(native, MutationChecklist(Add("More")))
    )
    assert "- [ ] Finished" in body_written(
        planned(native, MutationChecklist(Check(Item(0, None), done=False)))
    )
    assert "Finished" not in body_written(
        planned(native, MutationChecklist(Remove(Item(0, None))))
    )


def test_an_unknown_checklist_item_is_refused() -> None:
    native = record().native
    assert refused(native, MutationChecklist(Remove(Item(5, None)))) == (
        "its checklist doesn't read"
    )
    assert refused(native, MutationChecklist(Remove(Item(-1, None)))) == (
        "its checklist doesn't read"
    )


def test_an_unreadable_footer_refuses_a_body_edit() -> None:
    native = replace(
        record().native, body="Words\n\n```project-data\nschema =\n```\n"
    )
    assert refused(native, MutationSet("branch", Text("x"))).startswith(
        "invalid project-data"
    )
    unclosed = replace(
        record().native, body="Words\n\n```project-data\nschema = 1\n"
    )
    assert (
        refused(unclosed, MutationBody("New")) == "unclosed project-data footer"
    )


def test_a_footer_entry_that_is_not_a_table_is_refused() -> None:
    native = replace(
        record().native,
        body='Words\n\n```project-data\nschema = 1\nfields = "no"\n```\n',
    )
    assert refused(native, MutationSet("branch", Text("x"))) == (
        "project-data fields isn't a table"
    )


def to_open(
    *mutations: Mutation, kind: str = "spec", stage: str | None = "shape"
) -> Change:
    opened = Entry(
        "2026-11-28T10:00:00Z", "devbox·claude", NoteEvent(), "opened."
    )
    issue = Issue(
        id=IssueId("7"),
        project=ProjectId("000001"),
        created=UnixMillis(1000),
        title="Open me on GitHub",
        kind=kind,
        status="open",
        stage=stage,
        fields=FrozenOrderedDict[str, Datum](),
        links=FrozenOrderedDict(),
        body="",
        sections=FrozenList(),
        checklist=FrozenList(),
        log=FrozenList(),
        notes=FrozenList(),
        branch="",
        canvases=FrozenList(),
    )
    return Change(
        observation_mapped(issue, body_new(FrozenList(["Problem"]), opened)),
        created=True,
        mutations=FrozenList((*mutations, MutationNote(opened))),
    )


def test_opening_an_issue_types_it_by_kind_and_settles_its_stage_on_the_board() -> (
    None
):
    flow = flow_of()
    config = configured(flow)
    change = to_open(
        MutationSet("stage", Text("shape")),
        MutationSet("branch", Text("opened")),
        MutationSet("created", Text("2026-11-28T10:00:00Z")),
    )
    create = opening(flow, config, change)
    assert not isinstance(create, Refused)
    assert create.title == "Open me on GitHub"
    assert create.labels == FrozenList()
    assert create.issue_type == "spec"
    assert settling(flow, config, change) == FrozenList([
        Board("Stage", None, "shape")
    ])
    assert create.body == (
        '## Problem\n\n```project-data\nschema = 1\n\n[fields]\nbranch = "opened"\n```\n'
    )


def test_opening_without_metadata_writes_no_footer() -> None:
    flow = flow_of()
    create = opening(flow, configured(flow), to_open())
    assert not isinstance(create, Refused)
    assert create.body == "## Problem\n"


def test_opening_carries_the_priority_and_the_milestone_onto_the_board() -> (
    None
):
    flow = flow_of()
    change = to_open(
        MutationSet("priority", Text("high")),
        MutationSet("milestone", Text("v1")),
    )
    assert settling(flow, configured(flow), change) == FrozenList([
        Board("Priority", None, "high"),
        Board("Stage", None, "shape"),
        Milestone(None, "v1"),
    ])


def test_opening_refuses_an_unknown_kind_or_stage() -> None:
    flow = flow_of()
    config = configured(flow)
    assert opening(flow, config, to_open(kind="nothing")) == Refused(
        'no kind is called "nothing"'
    )
    assert isinstance(opening(flow, config, to_open(stage="someday")), Refused)
    assert isinstance(settling(flow, config, to_open(stage="someday")), Refused)
