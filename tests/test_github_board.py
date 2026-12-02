from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.root import load
from home.core.flow.vocabulary import Colour, Flow, Role, Status
from home.core.github.access import AccessError, Repository, repository_parse
from home.core.github.board import (
    AUTO_ADD,
    ITEM_REOPENED,
    PRIORITY,
    STAGE,
    STATUS,
    Added,
    AddedItem,
    FieldCreate,
    FieldKeep,
    FieldName,
    FieldPlan,
    FieldUpdate,
    FieldValue,
    Held,
    SetUp,
    StatusField,
    StatusOption,
    Sync,
    View,
    Workflow,
    access_report,
    add_request,
    added_items,
    board_entry,
    colour,
    credential,
    field_of,
    field_plans,
    graphql_failure,
    held,
    issue_type,
    kind_of,
    option_for,
    set_up_report,
    status_named,
    synced,
    types_report,
    values,
    wanted_statuses,
    wanted_values,
    workflow_report,
    workflows_off,
)
from home.core.refusal import Refused

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

URL = "https://github.com/users/owner/projects/3"

NO_WORKFLOWS: FrozenList[Workflow] = FrozenList()


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def new(name: str, color: str, description: str) -> StatusOption:
    return StatusOption(None, name, color, description)


def repository(text: str) -> Repository:
    parsed = repository_parse(text)
    assert isinstance(parsed, Repository)
    return parsed


def view(
    stage: StatusField | None = None,
    priority: StatusField | None = None,
    workflows: FrozenList[Workflow] = NO_WORKFLOWS,
) -> View:
    return View(URL, None, stage, priority, workflows)


def test_an_added_status_gets_a_new_option_and_every_existing_option_keeps_its_id() -> (
    None
):
    statuses = [
        Status("open", Role.IDLE, Colour.GRAY),
        Status("ready", Role.STARTABLE, Colour.BLUE),
        Status("in-progress", Role.ACTIVE, Colour.YELLOW),
        Status("done", Role.TERMINAL, Colour.GREEN),
    ]
    existing = FrozenList([
        StatusOption("a1", "open", "GRAY", "idle"),
        StatusOption("b2", "in-progress", "YELLOW", "active"),
        StatusOption("c3", "done", "GREEN", "terminal"),
    ])
    sync = synced(wanted_statuses(statuses), existing)
    assert sync.options == FrozenList([
        StatusOption("a1", "open", "GRAY", "idle"),
        new("ready", "BLUE", "startable"),
        StatusOption("b2", "in-progress", "YELLOW", "active"),
        StatusOption("c3", "done", "GREEN", "terminal"),
    ])
    assert sync.removed == FrozenList()
    assert sync.changes(existing)


def test_an_adopted_board_keeps_its_option_ids_under_the_statuses_new_names() -> (
    None
):
    statuses = [
        Status("backlog", Role.IDLE, Colour.GRAY),
        Status("in-progress", Role.ACTIVE, Colour.YELLOW),
        Status("in-review", Role.REVIEW, Colour.PURPLE),
        Status("not-planned", Role.DROPPED, Colour.GRAY),
    ]
    existing = [
        StatusOption("7788d3c8", "Backlog", "GRAY", "Awaiting scope"),
        StatusOption("63989969", "Blocked", "RED", "An open blocked-by link"),
        StatusOption("c447b4f3", "In progress", "YELLOW", "Assigned"),
        StatusOption("dddb676f", "In review", "PURPLE", "An open PR closes it"),
    ]
    sync = synced(wanted_statuses(statuses), existing)
    assert sync.options == FrozenList([
        StatusOption("7788d3c8", "backlog", "GRAY", "Awaiting scope"),
        StatusOption("c447b4f3", "in-progress", "YELLOW", "Assigned"),
        StatusOption("dddb676f", "in-review", "PURPLE", "An open PR closes it"),
        new("not-planned", "GRAY", "dropped"),
    ])
    assert sync.removed == FrozenList(["Blocked"])


def test_a_board_in_line_with_its_statuses_needs_no_sync() -> None:
    statuses = [Status("ready", Role.STARTABLE, Colour.BLUE)]
    existing = [StatusOption("a1", "ready", "BLUE", "startable")]
    assert not synced(wanted_statuses(statuses), existing).changes(existing)


def test_a_status_without_a_colour_is_gray() -> None:
    statuses = [Status("open", Role.IDLE, None)]
    assert synced(wanted_statuses(statuses), []).options == FrozenList([
        new("open", "GRAY", "idle")
    ])
    assert colour(None) == "GRAY"


def test_access_names_each_ui_workflow_that_is_off_with_the_board_url() -> None:
    workflows = [
        Workflow("Item closed", enabled=True),
        Workflow(AUTO_ADD, enabled=True),
        Workflow(ITEM_REOPENED, enabled=False),
    ]
    assert workflow_report(URL, workflows) == (
        f"board workflow Item reopened is off; turn it on at {URL}/workflows\n"
    )
    assert workflows_off([]) == FrozenList([AUTO_ADD, ITEM_REOPENED])


def test_a_board_entry_names_only_a_board_id() -> None:
    assert board_entry("PVT_kw-1") == 'board = "PVT_kw-1"\n'
    assert isinstance(board_entry(""), Refused)
    assert board_entry('PVT"\nx = 1') == Refused(
        '"PVT\\"\\nx = 1" is not a board id'
    )


def test_the_board_credential_is_named_after_the_repository_owner() -> None:
    assert (
        credential(repository("JimLundin/sm-decomp"))
        == "fleet/github-boards-jimlundin"
    )


def test_an_option_matches_a_status_across_case_and_separators() -> None:
    options = [StatusOption("a", "In progress", "GRAY", "")]
    expected = next(iter(options))
    assert option_for(options, "in-progress") == expected
    assert option_for(options, "in_progress__") == expected
    assert option_for(options, "review") is None
    found = status_named(
        [Status("in-review", Role.REVIEW, Colour.PINK)], "In review"
    )
    assert found is not None
    assert found.name == "in-review"
    assert status_named([], "In review") is None


def test_board_fields_come_from_the_flow() -> None:
    declared = flow()
    assert field_of("stage") == STAGE
    assert field_of("priority") == PRIORITY
    assert field_of("branch") is None
    assert values(declared, STAGE) == FrozenList(
        stage.name for stage in declared.stages
    )
    assert values(declared, PRIORITY) == FrozenList([
        "low",
        "normal",
        "high",
        "urgent",
    ])
    assert values(declared, "Other") == FrozenList()


def test_an_issue_type_is_found_by_kind_without_regard_to_case() -> None:
    types = ["Spec", "Bug"]
    assert issue_type("spec", types) == "Spec"
    assert issue_type("task", types) is None
    assert kind_of(flow(), "SPEC") == "spec"
    assert kind_of(flow(), "epic") is None


def test_the_types_report_names_the_kinds_without_a_type() -> None:
    declared = flow()
    kinds = [kind.name for kind in declared.kinds]
    assert types_report(declared, kinds) == "issue types: one per kind\n"
    assert types_report(declared, ["spec"]) == (
        "issue types: no type is named after the kinds task, decision, review, bug; add them in the account's settings under Issue types\n"
    )


def test_an_add_request_aliases_each_issue_in_one_mutation() -> None:
    text, variables = add_request("B", ["X", "Y"])
    assert text == (
        "mutation($board: ID!, $c0: ID!, $c1: ID!) { i0: addProjectV2ItemById(input: {projectId: $board, contentId: $c0}) { item { id } } i1: addProjectV2ItemById(input: {projectId: $board, contentId: $c1}) { item { id } } }"
    )
    assert variables == FrozenOrderedDict({"board": "B", "c0": "X", "c1": "Y"})


def test_added_items_come_back_in_request_order_or_not_at_all() -> None:
    reply = {"i1": Added(AddedItem("b")), "i0": Added(AddedItem("a"))}
    assert added_items(reply, 2) == FrozenList(["a", "b"])
    assert added_items(reply, 3) is None
    assert added_items({}, 0) == FrozenList()


def test_held_values_name_the_status_as_the_flow_does() -> None:
    statuses = [Status("in-progress", Role.ACTIVE, Colour.YELLOW)]
    read = [
        FieldValue("In progress", "2026-01-02", FieldName(STATUS)),
        FieldValue("high", None, FieldName(PRIORITY)),
        FieldValue(None, "ignored", FieldName(STAGE)),
        FieldValue("lost", None, None),
    ]
    assert held(statuses, read) == Held(
        FrozenOrderedDict({PRIORITY: "high", STATUS: "in-progress"}),
        "2026-01-02",
    )
    assert held(statuses, []) == Held()


def test_a_graphql_failure_names_its_access_error() -> None:
    assert graphql_failure("FORBIDDEN") is AccessError.PERMISSION_DENIED
    assert (
        graphql_failure("INSUFFICIENT_SCOPES") is AccessError.PERMISSION_DENIED
    )
    assert graphql_failure("NOT_FOUND") is AccessError.REPOSITORY_UNAVAILABLE
    assert graphql_failure("RATE_LIMITED") is AccessError.RATE_LIMITED
    assert graphql_failure("OTHER") is AccessError.REQUEST_FAILED
    assert graphql_failure(None) is AccessError.REQUEST_FAILED


def test_field_plans_create_update_or_keep_each_field() -> None:
    declared = flow()
    stages = wanted_values(values(declared, STAGE))
    kept = StatusField("s", synced(stages, []).options)
    plans = field_plans(declared, view(stage=kept))
    assert [(plan.name, plan.write) for plan in plans] == [
        (STAGE, FieldKeep()),
        (PRIORITY, FieldCreate()),
    ]
    old = StatusField("p", FrozenList([StatusOption("o", "low", "GRAY", "")]))
    plans = field_plans(declared, view(stage=kept, priority=old))
    assert [plan.write for plan in plans] == [FieldKeep(), FieldUpdate("p")]


def test_a_set_up_report_lists_the_board_its_options_and_the_workflows() -> (
    None
):
    sync = Sync(
        FrozenList([new("open", "GRAY", "idle")]), FrozenList(["Blocked"])
    )
    field_sync = Sync(FrozenList([new("low", "GRAY", "")]), FrozenList(["old"]))
    on = FrozenList([Workflow(AUTO_ADD, enabled=True)])
    report = set_up_report(
        SetUp(
            "PVT_1",
            view(workflows=on),
            sync,
            FrozenList([FieldPlan(PRIORITY, field_sync, FieldCreate())]),
            3,
        )
    )
    assert report == (
        "created board PVT_1 and wrote its id to home.toml\n"
        f"board: {URL}\n"
        "status options: open\n"
        "removed status options: Blocked\n"
        "Priority options: low\n"
        "removed Priority options: old\n"
        "added 3 open issues\n"
        f"board workflow Item reopened is off; turn it on at {URL}/workflows\n"
    )
    bare = set_up_report(
        SetUp(None, view(), Sync(FrozenList(), FrozenList()), FrozenList(), 0)
    )
    assert bare.startswith(f"board: {URL}\nstatus options: \n")


def test_an_access_report_says_whether_a_board_is_reachable() -> None:
    on = FrozenList([Workflow(AUTO_ADD, enabled=True)])
    assert access_report("work", view(workflows=on)) == (
        f"board: accessible at {URL}\nboard workflow Item reopened is off; turn it on at {URL}/workflows\n",
        False,
    )
    assert access_report("work", None) == (
        "board: none yet; `home project board work` creates it\n",
        False,
    )
    assert access_report("work", AccessError.RATE_LIMITED) == (
        "board: request was rate limited\n",
        True,
    )
