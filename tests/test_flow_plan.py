from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.change import (
    Context,
    Edit,
    EditChange,
    EditNew,
    MutationMove,
    MutationNote,
    MutationRelate,
    MutationSet,
    Planned,
)
from home.core.flow.plan import plan
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import (
    Add,
    Check,
    Checklist,
    ChecklistItem,
    Datum,
    Issue,
    IssueChange,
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
from home.core.issue.observation import (
    Invalid,
    Observation,
    Unreadable,
    observation,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.project import listed
from home.core.refusal import Refused

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

FOLDER = ProjectId("7w85je")

OTHER = ProjectId("7w85jf")

PROJECTS = (
    f'\n[projects.{FOLDER}]\nname = "home"\ntitle = "Home"\n'
    'root = "e22b7f7b2976650400965d4147ba771675f96076"\n'
    f'[projects.{FOLDER}.backends.tracker]\nadapter = "github"\nresource = "owner/repo"\n'
    f'[projects.{OTHER}]\nname = "other"\ntitle = "Other"\n'
    'root = "e22b7f7b2976650400965d4147ba771675f96076"\n'
    f'[projects.{OTHER}.backends.tracker]\nadapter = "github"\nresource = "owner/other"\n'
)

SPEC = IssueId("11")

TASK = IssueId("24")

NOW = UnixMillis(1_795_348_800_000)

BY = "laptop·claude"

STAMP = "2026-11-22T12:00:00Z"

SPEC_BODY = "\n## Problem\n\n## Intended design\n\n## Acceptance\n\n## Notes\n\n- 2026-11-21T19:53:48Z laptop·claude note: written.\n"

TASK_BODY = "\n## What\n\n## Notes\n\n- 2026-11-21T20:41:27Z laptop·claude note: sliced.\n"

CONTEXT = Context(NOW, BY)


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def blank(identity: IssueId, kind: str, title: str, stage: str | None) -> Issue:
    return Issue(
        identity,
        FOLDER,
        None,
        title,
        kind,
        "open",
        stage,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
    )


def spec_observed(stage: str = "spec") -> Observation:
    issue = blank(SPEC, "spec", "The flow", stage)
    return observation(issue, body_of(SPEC_BODY))


def task_observed(text: str = TASK_BODY) -> Observation:
    issue = replace(
        blank(TASK, "task", "Write it", None),
        links=FrozenOrderedDict({
            "parent": FrozenList((IssueKey(FOLDER, SPEC),))
        }),
    )
    return observation(issue, body_of(text))


def home(stage: str = "spec", text: str = TASK_BODY) -> Snapshot:
    return snapshot_of(
        Inputs(
            flow(),
            listed(FLOW_TEXT + PROJECTS),
            FrozenList((spec_observed(stage), task_observed(text))),
        )
    )


def planned(
    edit: Edit,
    snapshot: Snapshot | None = None,
    observed: Observation | None = None,
) -> Planned | Refused:
    seen = snapshot if snapshot is not None else home()
    known = (
        observed
        if observed is not None
        else seen.observation(
            FOLDER, edit.id if isinstance(edit, EditChange) else IssueId("none")
        )
    )
    return plan(seen, edit, known, CONTEXT)


def accepted(edit: Edit, snapshot: Snapshot | None = None) -> Planned:
    result = planned(edit, snapshot)
    assert isinstance(result, Planned), result
    return result


def refusal(edit: Edit, snapshot: Snapshot | None = None) -> str:
    result = planned(edit, snapshot)
    assert isinstance(result, Refused), result
    return result.reason


def changing(identity: IssueId, *changes: IssueChange) -> EditChange:
    return EditChange(FOLDER, identity, FrozenList(changes))


def new(kind: str, title: str, *fields: tuple[str, Datum]) -> EditNew:
    return EditNew(NewIssue(FOLDER, kind, title, FrozenList(fields)))


def body_text(result: Planned) -> str:
    body = result.change.observation.body()
    assert body is not None
    return body.text()


def issue_of(result: Planned) -> Issue:
    issue = result.change.observation.issue()
    assert issue is not None
    return issue


def test_a_new_issue_gets_its_sections_and_a_log_that_check_accepts() -> None:
    result = accepted(
        new(
            "task",
            "Wire-it",
            ("parent", Text(str(SPEC))),
            ("blocked_by", Texts(FrozenList((str(TASK),)))),
        )
    )
    issue = issue_of(result)
    assert result.change.created
    assert result.subject == "home new"
    assert result.warnings == FrozenList()
    assert (issue.title, issue.kind, issue.status, issue.stage) == (
        "Wire-it",
        "task",
        "open",
        None,
    )
    assert issue.created == NOW
    assert issue.fields.get("created") == Text(STAMP)
    assert issue.links.get("parent") == FrozenList((IssueKey(FOLDER, SPEC),))
    assert issue.links.get("blocked_by") == FrozenList((
        IssueKey(FOLDER, TASK),
    ))
    assert body_text(result) == (
        f"\n## What\n\n## Acceptance\n\n## Notes\n\n- {STAMP} {BY} note: opened.\n"
    )
    assert [type(mutation) for mutation in result.change.mutations] == [
        MutationRelate,
        MutationRelate,
        MutationSet,
        MutationNote,
    ]


def test_a_new_issue_names_its_stage() -> None:
    result = accepted(new("spec", "Stage-it", ("stage", Text(" shape "))))
    assert issue_of(result).stage == "shape"


def test_a_field_given_twice_or_the_created_field_is_refused() -> None:
    twice = new(
        "task", "T", ("priority", Text("high")), ("priority", Text("low"))
    )
    assert refusal(twice) == "priority: is given more than once"
    created = new("task", "T", ("created", Text("2026-11-21T00:00:00Z")))
    assert refusal(created) == "created: is given more than once"


def test_a_new_issue_needs_a_known_project_kind_and_a_title() -> None:
    elsewhere = EditNew(
        NewIssue(ProjectId("abcdef"), "task", "T", FrozenList())
    )
    assert refusal(elsewhere) == "no project is called abcdef"
    assert refusal(new("saga", "T")) == "no kind is called saga"
    assert refusal(new("task", "  ")) == "an issue needs a title"


def test_a_structural_problem_refuses_the_write() -> None:
    dangling = refusal(new("task", "T", ("parent", Text("21"))))
    assert "parent: 21 is no issue" in dangling
    undeclared = refusal(new("task", "T", ("severity", Text("high"))))
    assert 'severity: is not a field or relation of "task"' in undeclared
    blocking = accepted(changing(SPEC, SetField("blocked_by", Text(str(TASK)))))
    assert blocking.change.mutations
    cycle_home = snapshot_of(
        Inputs(
            flow(),
            listed(FLOW_TEXT + PROJECTS),
            FrozenList((
                observation(
                    replace(
                        blank(SPEC, "spec", "The flow", "spec"),
                        links=FrozenOrderedDict({
                            "blocked_by": FrozenList((IssueKey(FOLDER, TASK),))
                        }),
                    ),
                    body_of(SPEC_BODY),
                ),
                task_observed(),
            )),
        )
    )
    cycle = refusal(
        changing(TASK, SetField("blocked_by", Text(str(SPEC)))), cycle_home
    )
    assert "blocked_by: is part of a cycle" in cycle


def test_a_link_needs_an_id_a_known_project_or_a_single_target() -> None:
    assert (
        refusal(changing(TASK, SetField("parent", Text("a b c"))))
        == '"a b c" is not <id> or <project> <id>'
    )
    assert (
        refusal(changing(TASK, SetField("parent", Text("nowhere 11"))))
        == "no project is called nowhere"
    )
    assert (
        refusal(
            changing(TASK, SetField("parent", Texts(FrozenList(("a", "b")))))
        )
        == "points to one issue, not a list"
    )
    linked = accepted(changing(TASK, SetField("parent", Text("home 11"))))
    assert any(
        isinstance(item, MutationRelate) for item in linked.change.mutations
    )


def test_a_link_to_another_project_names_the_slash_form() -> None:
    reason = refusal(changing(TASK, SetField("parent", Text("home/11"))))
    assert reason == (
        '"home/11" is no issue ID of home: name another project\'s issue as <project> <id>, like "home 11"'
    )


def test_a_blocker_in_another_project_is_linked_by_its_project_and_id() -> None:
    abroad = observation(
        replace(blank(IssueId("5"), "task", "Elsewhere", None), project=OTHER),
        body_of(TASK_BODY),
    )
    snapshot = snapshot_of(
        Inputs(
            flow(),
            listed(FLOW_TEXT + PROJECTS),
            FrozenList((spec_observed(), task_observed(), abroad)),
        )
    )
    linked = accepted(
        changing(TASK, SetField("blocked_by", Text("other 5"))), snapshot
    )
    target = IssueKey(OTHER, IssueId("5"))
    assert issue_of(linked).links.get("blocked_by") == FrozenList((target,))
    assert MutationRelate(
        "blocked_by", many=True, targets=FrozenList((target,))
    ) in (linked.change.mutations)


def test_a_missing_section_is_written_with_a_warning() -> None:
    result = accepted(changing(TASK, NoteChange("checked")))
    assert result.subject == f"home {TASK}"
    assert result.warnings == FrozenList(('lacks the section "Acceptance"',))
    assert body_text(result).endswith(
        f"- 2026-11-21T20:41:27Z {BY} note: sliced.\n- {STAMP} {BY} note: checked\n"
    )


def test_a_move_logs_where_from_and_why_and_marks_an_unusual_one() -> None:
    usual = accepted(
        changing(
            SPEC, Move(Part.STAGE, "slice", "by the owner", signed_off=True)
        )
    )
    assert issue_of(usual).stage == "slice"
    assert body_text(usual).endswith(
        f"- {STAMP} {BY} stage spec→slice: signed off: by the owner\n"
    )
    assert MutationMove(Part.STAGE, "slice") in usual.change.mutations
    unusual = accepted(
        changing(
            SPEC, Move(Part.STAGE, "land", "skipping ahead", signed_off=True)
        )
    )
    assert body_text(unusual).endswith(
        "stage spec→land: signed off: skipping ahead (unusual move)\n"
    )
    status = accepted(
        changing(TASK, Move(Part.STATUS, "ready", "", signed_off=False))
    )
    assert issue_of(status).status == "ready"
    assert body_text(status).endswith("status open→ready: \n")
    signed_blank = accepted(
        changing(SPEC, Move(Part.STAGE, "slice", "", signed_off=True))
    )
    assert body_text(signed_blank).endswith("stage spec→slice: signed off\n")


def test_a_move_to_an_unknown_status_or_stage_says_what_is_known() -> None:
    status = refusal(
        changing(TASK, Move(Part.STATUS, "started", "", signed_off=False))
    )
    assert status.startswith(
        "no status is called started; its project's board has open, ready"
    )
    stage = refusal(
        changing(SPEC, Move(Part.STAGE, "nowhere", "", signed_off=False))
    )
    assert stage == "no stage is called nowhere"


def test_a_spec_enters_a_sign_off_stage_only_signed_off() -> None:
    for origin, target in (("spec", "slice"), ("review", "land")):
        snapshot = home(origin)
        unsigned = refusal(
            changing(SPEC, Move(Part.STAGE, target, "ready", signed_off=False)),
            snapshot,
        )
        assert (
            unsigned
            == f"entering the stage {target} needs its sign-off; fix: add `--signed-off` once the owner has signed off"
        )
        signed = accepted(
            changing(SPEC, Move(Part.STAGE, target, "", signed_off=True)),
            snapshot,
        )
        assert f"stage {origin}→{target}: signed off" in body_text(signed)
    for origin in ("review", "land"):
        rework = accepted(
            changing(SPEC, Move(Part.STAGE, "build", "", signed_off=False)),
            home(origin),
        )
        assert issue_of(rework).stage == "build"


def test_a_stage_or_status_is_moved_not_set() -> None:
    assert (
        refusal(changing(TASK, SetField("status", Text("done"))))
        == "a status changes by a move, not by setting a field"
    )
    assert (
        refusal(changing(TASK, SetField("stage", Text("done"))))
        == "a stage changes by a move, not by setting a field"
    )


def test_an_issue_s_own_words_are_refused_as_fields_in_the_flow_s_terms() -> (
    None
):
    reasons = [
        refusal(changing(TASK, SetField(field, Text("x"))))
        for field in ("kind", "id", "title")
    ]
    assert reasons == [
        "an issue's kind doesn't change",
        "an issue's id doesn't change",
        "the title changes by retitling, not by setting a field",
    ]


def test_a_title_is_retitled_and_set_fields_are_logged_together() -> None:
    result = accepted(
        changing(
            TASK, Title(" Write-it-well "), SetField("priority", Text("high"))
        )
    )
    issue = issue_of(result)
    assert issue.title == "Write-it-well"
    assert issue.fields.get("priority") == Text("high")
    assert body_text(result).endswith(
        f"- {STAMP} {BY} note: set title=Write-it-well, priority=high.\n"
    )
    assert refusal(changing(TASK, Title(" "))) == "an issue needs a title"
    assert refusal(changing(TASK, NoteChange(" "))) == "a note needs text"


def test_a_note_of_several_lines_is_indented_under_its_first() -> None:
    result = accepted(changing(TASK, NoteChange("first\nsecond")))
    assert body_text(result).endswith(f"- {STAMP} {BY} note: first\n  second\n")


def test_a_body_is_replaced_and_a_checklist_item_added_checked_and_removed() -> (
    None
):
    described = accepted(changing(TASK, BodyChange("Wire it up.")))
    assert body_text(described).startswith("\nWire it up.\n\n## Notes\n")
    add_docs = accepted(changing(TASK, Checklist(Add("the docs"))))
    assert issue_of(add_docs).checklist == FrozenList((
        ChecklistItem(done=False, text="the docs"),
    ))
    listed_task = home(
        text=TASK_BODY.replace(
            "## Notes",
            "## Checklist\n- [ ] the docs\n- [ ] the tests\n\n## Notes",
        )
    )
    checked = accepted(
        changing(TASK, Checklist(Check(Item(1, None), done=True))), listed_task
    )
    assert (
        "## Checklist\n- [ ] the docs\n- [x] the tests\n\n## Notes"
        in body_text(checked)
    )
    removed = accepted(
        changing(TASK, Checklist(Remove(Item(0, None)))), listed_task
    )
    assert issue_of(removed).checklist == FrozenList((
        ChecklistItem(done=False, text="the tests"),
    ))
    assert (
        refusal(changing(TASK, Checklist(Check(Item(2, None), done=True))))
        == "the checklist has no item 3"
    )
    assert (
        refusal(changing(TASK, Checklist(Add(" "))))
        == "a checklist item needs text"
    )


def test_a_checklist_edit_changes_the_item_the_graph_read_at_its_place() -> (
    None
):
    text = TASK_BODY.replace(
        "## What\n\n",
        "## What\n\n```\n## Checklist\n- [ ] an example\n```\n\n##  Checklist \n- [ ] first\n~~~\n- [ ] fenced\n~~~\n- [ ] second\n\n",
    )
    snapshot = home(text=text)
    checked = accepted(
        changing(TASK, Checklist(Check(Item(1, None), done=True))), snapshot
    )
    assert issue_of(checked).checklist == FrozenList((
        ChecklistItem(done=False, text="first"),
        ChecklistItem(done=True, text="second"),
    ))
    assert "~~~\n- [ ] fenced\n~~~\n- [x] second\n" in body_text(checked)
    removed = accepted(
        changing(TASK, Checklist(Remove(Item(0, None)))), snapshot
    )
    assert issue_of(removed).checklist == FrozenList((
        ChecklistItem(done=False, text="second"),
    ))


def test_a_checklist_item_picked_from_a_stale_list_is_refused() -> None:
    stale = Item(0, FrozenList((ChecklistItem(done=False, text="gone"),)))
    assert (
        refusal(changing(TASK, Checklist(Check(stale, done=True))))
        == "the checklist changed; select the item again"
    )
    assert (
        refusal(changing(TASK, Checklist(Remove(Item(0, None)))))
        == "the checklist has no item 1"
    )


def test_a_new_issue_writes_when_it_opened_in_its_created_field_whatever_it_is_called() -> (
    None
):
    renamed_flow = load(
        FLOW_TEXT.replace('name = "created"', 'name = "opened_at"', 1)
    )
    assert isinstance(renamed_flow, Flow)
    renamed = replace(home(), flow=renamed_flow)
    result = accepted(new("task", "Wire-it"), renamed)
    assert issue_of(result).fields.get("opened_at") == Text(STAMP)
    roleless_flow = load(FLOW_TEXT.replace('role = "created"\n', "", 1))
    assert isinstance(roleless_flow, Flow)
    roleless = accepted(
        new("task", "Wire-it"), replace(home(), flow=roleless_flow)
    )
    assert issue_of(roleless).fields.get("created") is None


def test_an_edit_to_an_issue_that_doesn_t_read_says_what_is_wrong_with_it() -> (
    None
):
    broken = Observation(
        Invalid(Unreadable(TASK, FOLDER, None, None, None, "title: is missing"))
    )
    result = plan(home(), changing(TASK, NoteChange("hello")), broken, CONTEXT)
    assert result == Refused(
        f"{TASK} doesn't read as the flow declares: title: is missing"
    )


def test_an_edit_to_a_missing_issue_names_the_project() -> None:
    assert (
        refusal(changing(IssueId("21"), NoteChange("x")))
        == "no issue 21 in home"
    )


def test_a_flow_that_does_not_load_refuses_every_edit() -> None:
    snapshot = replace(home(), flow=Refused("home.toml: not found"))
    assert refusal(new("task", "T"), snapshot) == "home.toml: not found"
