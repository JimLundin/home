from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.root import load
from home.core.flow.vocabulary import (
    Board,
    Colour,
    FieldRole,
    FieldTypeBool,
    FieldTypeEnum,
    FieldTypeText,
    FieldTypeTexts,
    FieldTypeTime,
    Flow,
    Role,
    Status,
)
from home.core.ids import ProjectId
from home.core.issue.model import Issue
from home.core.issue_ids import IssueId

FLOW = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

OWN = ProjectId("a1fa00")

OTHER = ProjectId("b2fb00")


def loaded() -> Flow:
    flow = load(FLOW)
    assert isinstance(flow, Flow)
    return flow


def with_board(flow: Flow) -> Flow:
    board = Board(
        OWN,
        FrozenList((
            Status("todo", Role.IDLE, None),
            Status("busy", Role.ACTIVE, Colour.RED),
        )),
    )
    return Flow(
        flow.default_kind,
        flow.default_board,
        FrozenList((board,)),
        flow.fields,
        flow.kinds,
        flow.relations,
        flow.stages,
        flow.rules,
    )


def issue_in(project: ProjectId, status: str) -> Issue:
    return Issue(
        IssueId("00000001"),
        project,
        None,
        "title",
        "task",
        status,
        None,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
        FrozenList(),
    )


def located(flow: Flow, name: str) -> tuple[str, bool] | None:
    match flow.relation(name):
        case (relation, reverse):
            return (relation.name, reverse)
        case None:
            return None


def test_a_relation_is_found_by_its_name_or_its_reverse() -> None:
    flow = loaded()
    assert [
        located(flow, name)
        for name in ("parent", "children", "blocks", "sibling")
    ] == [("parent", False), ("parent", True), ("blocked_by", True), None]


def test_a_relation_with_no_kinds_listed_joins_any_kind() -> None:
    flow = loaded()
    parent = flow.relation("parent")
    blocked_by = flow.relation("blocked_by")
    assert parent is not None
    assert blocked_by is not None
    parent_relation, _ = parent
    blocked_relation, _ = blocked_by
    assert (
        parent_relation.starts_from("task"),
        parent_relation.starts_from("spec"),
        parent_relation.reaches("spec"),
        parent_relation.reaches("task"),
    ) == (True, False, True, False)
    assert (
        blocked_relation.starts_from("task"),
        blocked_relation.starts_from("spec"),
        blocked_relation.reaches("spec"),
        blocked_relation.reaches("task"),
    ) == (True, True, True, True)


def test_a_field_s_role_is_read_with_it() -> None:
    flow = loaded()
    roles = [flow.field_with("task", role) for role in FieldRole]
    assert [field.name if field is not None else None for field in roles] == [
        "labels",
        "branch",
        "created",
    ]
    assert flow.field_with("task", FieldRole.LABELS) == flow.field(
        "task", "labels"
    )


def test_a_field_role_takes_its_type() -> None:
    assert FieldRole.LABELS.takes() == FieldTypeTexts()
    assert FieldRole.BRANCH.takes() == FieldTypeText()
    assert FieldRole.CREATED.takes() == FieldTypeTime()
    assert FieldTypeBool() != FieldTypeEnum(FrozenList(("a",)))


def test_a_kind_sees_the_flow_fields_and_its_own() -> None:
    flow = loaded()
    assert [field.name for field in flow.fields_of("decision")] == [
        "priority",
        "labels",
        "branch",
        "created",
        "method",
    ]
    assert [field.name for field in flow.fields_of("unknown")] == [
        "priority",
        "labels",
        "branch",
        "created",
    ]
    assert flow.field("decision", "method") is not None
    assert flow.field("task", "method") is None
    assert flow.field_with("unknown", FieldRole.BRANCH) is not None


def test_kinds_and_stages_are_found_by_name() -> None:
    flow = loaded()
    kind = flow.kind("bug")
    stage = flow.stage("land")
    assert kind is not None
    assert kind.icon == "bug"
    assert stage is not None
    assert stage.sign_off is True
    assert flow.kind("epic") is None
    assert flow.stage("epic") is None


def test_a_project_without_a_board_uses_the_default_board() -> None:
    flow = with_board(loaded())
    assert flow.board(OTHER) == flow.default_board
    assert [status.name for status in flow.board(OWN)] == ["todo", "busy"]
    assert flow.status(OTHER, "ready") is not None
    assert flow.status(OWN, "ready") is None
    assert flow.status(OWN, "busy") == Status("busy", Role.ACTIVE, Colour.RED)


def test_a_status_name_gives_the_role_of_an_issue() -> None:
    flow = with_board(loaded())
    assert flow.role(issue_in(OTHER, "done")) == Role.TERMINAL
    assert flow.role(issue_in(OWN, "busy")) == Role.ACTIVE
    assert flow.role(issue_in(OWN, "done")) is None


def test_a_role_names_the_first_status_holding_it() -> None:
    flow = with_board(loaded())
    assert flow.holding(OTHER, Role.REVIEW) == "review"
    assert flow.holding(OWN, Role.ACTIVE) == "busy"
    assert flow.holding(OWN, Role.REVIEW) is None


def test_a_role_is_spoken_as_its_word() -> None:
    assert [role.word() for role in Role] == [
        "idle",
        "startable",
        "active",
        "review",
        "terminal",
        "dropped",
    ]
    assert [role.word() for role in FieldRole] == [
        "labels",
        "branch",
        "created",
    ]
