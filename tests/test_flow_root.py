from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from ordered import FrozenList

from home.core.flow.root import (
    admitted,
    decoded,
    load,
    project_board,
    toml_time,
    type_word,
)
from home.core.flow.vocabulary import (
    Flow,
    LiteralBool,
    LiteralText,
    PredicateAcross,
    PredicateAll,
    PredicateAny,
    PredicateField,
    PredicateFrom,
    PredicateHas,
    PredicateHasSection,
    PredicateKind,
    PredicateNot,
    PredicateStage,
    PredicateStatusRole,
    Quantifier,
    Role,
    Severity,
    Shape,
)
from home.core.issue.model import Bool, Text, Texts
from home.core.refusal import Refused

FLOW = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

FIELD_BRANCH = 'name = "branch"\ntype = "text"\n'

FLAG_FIELD = (
    '[[field]]\nname = "flag"\ntype = "bool"\n\n[[kind]]\nname = "spec"'
)

LAST_REQUIRE = 'require = { has = "parent" }'

DECISION_RULE = 'when = { all = [{ kind = "decision" }, { status_role = "terminal" }] }\nrequire = { has_section = "Answer" }'

NEW_TYPE_FAILURE = "field[2]: default: invalid type, expected text, a list of text, true or false, or a time"

MOVE_FAILURE = "a rule's require weighs a move only where its when does"

RELATION_TAKEN = "is already a relation's name or reverse"


def edited(old: str, new: str) -> Flow | Refused:
    assert old in FLOW
    return load(FLOW.replace(old, new, 1))


def failure(old: str, new: str) -> str:
    result = edited(old, new)
    assert isinstance(result, Refused)
    return result.reason


def with_flag(extra: str = "") -> Flow | Refused:
    return load(
        FLOW.replace('[[kind]]\nname = "spec"', FLAG_FIELD, 1).replace(
            LAST_REQUIRE, extra or LAST_REQUIRE
        )
    )


def required(text: str) -> str:
    return failure(LAST_REQUIRE, f"require = {text}")


def loaded() -> Flow:
    flow = load(FLOW)
    assert isinstance(flow, Flow)
    return flow


def test_the_home_s_flow_loads_in_the_order_it_declares() -> None:
    flow = loaded()
    assert flow.default_kind == "task"
    assert [(status.name, status.role) for status in flow.default_board] == [
        ("open", Role.IDLE),
        ("ready", Role.STARTABLE),
        ("active", Role.ACTIVE),
        ("review", Role.REVIEW),
        ("done", Role.TERMINAL),
        ("dropped", Role.DROPPED),
    ]
    assert [kind.name for kind in flow.kinds] == [
        "spec",
        "task",
        "decision",
        "review",
        "bug",
    ]
    assert [stage.name for stage in flow.stages] == [
        "intake",
        "shape",
        "spec",
        "slice",
        "build",
        "review",
        "land",
    ]
    assert [(relation.name, relation.shape) for relation in flow.relations] == [
        ("parent", Shape.HIERARCHY),
        ("blocked_by", Shape.DEPENDENCY),
    ]
    assert len(flow.rules) == 4
    assert flow.boards == FrozenList()


def test_a_rule_reads_as_composed_predicates() -> None:
    first = next(iter(loaded().rules))
    assert first.severity == Severity.WARN
    assert first.when == PredicateAll(
        FrozenList((PredicateKind("spec"), PredicateStatusRole(Role.TERMINAL)))
    )
    assert first.require == PredicateAcross(
        Quantifier.ANY,
        "children",
        PredicateAll(
            FrozenList((
                PredicateKind("review"),
                PredicateField("focus", LiteralText("design")),
                PredicateStatusRole(Role.TERMINAL),
            ))
        ),
    )


def test_a_kind_without_a_label_is_labelled_by_its_name() -> None:
    flow = edited('label = "Spec"\n', "")
    assert isinstance(flow, Flow)
    assert next(iter(flow.kinds)).label == "spec"
    assert next(iter(loaded().kinds)).label == "Spec"


def test_every_role_needs_a_status() -> None:
    assert (
        failure(
            '[[status]]\nname = "dropped"\nrole = "dropped"\ncolour = "gray"\n',
            "",
        )
        == 'flow: no status has the role "dropped"'
    )


def test_a_relation_points_only_at_declared_kinds() -> None:
    assert (
        failure('to = ["spec"]', 'to = ["epic"]')
        == 'relation[0].to[0]: no kind is called "epic"'
    )
    assert (
        failure('from = ["task", ', 'from = ["epic", ')
        == 'relation[0].from[0]: no kind is called "epic"'
    )


@pytest.mark.parametrize("word", ["tree", "ref", "refs"])
def test_a_field_has_a_known_type_and_a_reference_is_a_relation(
    word: str,
) -> None:
    assert (
        failure('type = "texts"', f'type = "{word}"')
        == "field[1]: type: Input should be 'enum', 'text', 'texts', 'time' or 'bool'"
    )


def test_a_default_is_a_value_of_its_field_s_type() -> None:
    def typed(default: str) -> str:
        return failure(FIELD_BRANCH, f"{FIELD_BRANCH}default = {default}\n")

    assert typed("true") == "field[2].default: is not text"
    assert typed('["a"]') == "field[2].default: is not text"
    assert typed("3") == NEW_TYPE_FAILURE
    assert typed("[1]") == NEW_TYPE_FAILURE
    assert (
        failure(
            'name = "labels"\ntype = "texts"\n',
            'name = "labels"\ntype = "texts"\ndefault = "app"\n',
        )
        == "field[1].default: is not a list of text"
    )
    assert isinstance(
        edited(
            'name = "created"\ntype = "time"\n',
            'name = "created"\ntype = "time"\ndefault = 2026-11-22T00:00:00Z\n',
        ),
        Flow,
    )


def test_defaults_of_every_type_are_read() -> None:
    texted = edited(FIELD_BRANCH, f'{FIELD_BRANCH}default = "main"\n')
    assert isinstance(texted, Flow)
    assert [field.default for field in texted.fields] == [
        Text("normal"),
        None,
        Text("main"),
        None,
    ]
    listed = edited(
        'name = "labels"\ntype = "texts"\n',
        'name = "labels"\ntype = "texts"\ndefault = ["a", "b"]\n',
    )
    assert isinstance(listed, Flow)
    assert [field.default for field in listed.fields] == [
        Text("normal"),
        Texts(FrozenList(("a", "b"))),
        None,
        None,
    ]
    timed = edited(
        'name = "created"\ntype = "time"\n',
        'name = "created"\ntype = "time"\ndefault = 2026-11-22T00:00:00Z\n',
    )
    assert isinstance(timed, Flow)
    *_, last_timed = timed.fields
    assert last_timed.default == Text("2026-11-22T00:00:00Z")
    flagged = load(
        FLOW.replace(
            '[[kind]]\nname = "spec"',
            '[[field]]\nname = "flag"\ntype = "bool"\ndefault = true\n\n[[kind]]\nname = "spec"',
            1,
        )
    )
    assert isinstance(flagged, Flow)
    *_, last_field = flagged.fields
    assert last_field.default == Bool(flag=True)


def test_an_enum_needs_a_value() -> None:
    assert (
        failure(
            'values = ["low", "normal", "high", "urgent"]\ndefault = "normal"',
            "values = []",
        )
        == "field[0].values: an enum needs at least one value"
    )


@pytest.mark.parametrize("word", ["from", "to"])
def test_a_rule_s_require_weighs_a_move_only_where_its_when_does(
    word: str,
) -> None:
    assert (
        failure(
            'require = { has_section = "Answer" }',
            f'require = {{ {word} = {{ has_section = "Answer" }} }}',
        )
        == f"rule[2].require.{word}: {MOVE_FAILURE}"
    )


def test_a_when_that_weighs_a_move_lets_its_require_do_so() -> None:
    flow = edited(
        'when = { all = [{ kind = "decision" }, { status_role = "terminal" }] }',
        'when = { from = { kind = "decision" } }',
    )
    assert isinstance(flow, Flow)
    assert next(iter(flow.rules[2:])).when == PredicateFrom(
        PredicateKind("decision")
    )


@pytest.mark.parametrize(
    "when",
    [
        '{ not = { to = { kind = "task" } } }',
        '{ all = [{ kind = "task" }, { from = { kind = "task" } }] }',
        '{ any = [{ kind = "task" }, { to = { kind = "task" } }] }',
        '{ all = { via = "blocked_by", where = { from = { kind = "task" } } } }',
    ],
)
def test_a_move_is_weighed_through_every_connective(when: str) -> None:
    flow = edited(
        DECISION_RULE,
        f'when = {when}\nrequire = {{ to = {{ has_section = "Answer" }} }}',
    )
    assert isinstance(flow, Flow)


def test_a_when_without_a_move_refuses_one_in_its_require() -> None:
    assert (
        failure(
            DECISION_RULE,
            'when = { not = { kind = "task" } }\nrequire = { to = { has_section = "Answer" } }',
        )
        == f"rule[2].require.to: {MOVE_FAILURE}"
    )


def test_every_atom_and_connective_reads() -> None:
    flow = edited(
        LAST_REQUIRE,
        'require = { all = [{ stage = "build" }, { has = "stage" }, { has = "priority" }, { not = { field = { priority = "low" } } }, { field = { created = 2026-11-22T10:12:00Z } }, { any = [{ has_section = "Q" }] }, { none = { via = "parent", where = { kind = "spec" } } }] }',
    )
    assert isinstance(flow, Flow)
    *_, last = flow.rules
    assert last.require == PredicateAll(
        FrozenList((
            PredicateStage("build"),
            PredicateHas("stage"),
            PredicateHas("priority"),
            PredicateNot(PredicateField("priority", LiteralText("low"))),
            PredicateField("created", LiteralText("2026-11-22T10:12:00Z")),
            PredicateAny(FrozenList((PredicateHasSection("Q"),))),
            PredicateAcross(Quantifier.NONE, "parent", PredicateKind("spec")),
        ))
    )


def test_a_bool_field_matches_a_bool_literal() -> None:
    flow = with_flag("require = { field = { flag = true } }")
    assert isinstance(flow, Flow)
    *_, last = flow.rules
    assert last.require == PredicateField("flag", LiteralBool(value=True))


def test_a_bool_field_refuses_text() -> None:
    assert with_flag('require = { field = { flag = "yes" } }') == Refused(
        "rule[3].require.field.flag: is not true or false"
    )


def test_a_predicate_names_the_path_of_what_it_gets_wrong() -> None:
    assert (
        failure(
            '{ field = { focus = "design" } }',
            '{ field = { focus = "taste" } }',
        )
        == 'rule[0].require.any.where.all[1].field.focus: "taste" is not one of its values'
    )
    assert failure(
        '{ kind = "review" },\n', '{ colour = "review" },\n'
    ).startswith("rule[0].require.any.where.all[0].colour: is not an atom")
    assert (
        failure('via = "children"', 'via = "siblings"')
        == 'rule[0].require.any.via: no relation or reverse is called "siblings"'
    )
    assert (
        failure('{ has = "parent" }', '{ has = "parent", kind = "spec" }')
        == "rule[3].require: a predicate has exactly one key"
    )
    assert (
        failure(
            '{ any = [{ kind = "decision" }, { kind = "review" }] }',
            '{ none = [{ kind = "decision" }] }',
        )
        == "rule[3].when.none: takes { via = <relation>, where = <predicate> }"
    )


def test_a_predicate_reports_each_malformed_shape() -> None:
    assert (
        required('"parent"')
        == "rule[3].require: is not a predicate, an inline table of one key"
    )
    assert required("{}") == "rule[3].require: a predicate has exactly one key"
    assert (
        required('{ kind = "epic" }')
        == 'rule[3].require.kind: no kind is called "epic"'
    )
    assert (
        required('{ stage = "epic" }')
        == 'rule[3].require.stage: no stage is called "epic"'
    )
    assert (
        required('{ has = "epic" }')
        == 'rule[3].require.has: no field or relation is called "epic"'
    )
    assert required("{ kind = 3 }") == "rule[3].require.kind: is not text"
    assert (
        required("{ has_section = 3 }")
        == "rule[3].require.has_section: is not text"
    )
    assert required('{ status_role = "gone" }').startswith(
        "rule[3].require.status_role: Input should be 'idle'"
    )
    assert (
        required('{ all = "x" }')
        == "rule[3].require.all: takes a list of predicates, or { via = <relation>, where = <predicate> }"
    )
    assert (
        required('{ any = [{ kind = "epic" }] }')
        == 'rule[3].require.any[0].kind: no kind is called "epic"'
    )
    assert required('{ all = { via = "parent" } }').startswith(
        "rule[3].require.all: where: Field required"
    )
    assert (
        required('{ not = { kind = "epic" } }')
        == 'rule[3].require.not.kind: no kind is called "epic"'
    )


def test_a_field_predicate_reports_each_malformed_shape() -> None:
    assert (
        required('{ field = "x" }')
        == "rule[3].require.field: is not a field and its value, as { <field> = <value> }"
    )
    assert (
        required("{ field = {} }")
        == "rule[3].require.field: names exactly one field"
    )
    assert (
        required('{ field = { nothing = "x" } }')
        == "rule[3].require.field.nothing: no field is called that"
    )
    assert (
        required("{ field = { priority = 3 } }")
        == "rule[3].require.field.priority: is not text"
    )
    assert (
        required("{ field = { created = 3 } }")
        == "rule[3].require.field.created: is not text"
    )
    assert (
        required("{ field = { branch = 2026-11-22T10:12:00Z } }")
        == "rule[3].require.field.branch: is not text"
    )


def test_unknown_keys_and_duplicate_names_are_refused() -> None:
    assert (
        failure('name = "intake"\n', 'name = "intake"\nskill = "x"\n')
        == "stage[0]: skill: Extra inputs are not permitted"
    )
    assert (
        failure('name = "slice"', 'name = "shape"')
        == 'stage[3].name: another stage is also called "shape"'
    )
    assert (
        failure('reverse = "blocks"', 'reverse = "children"')
        == f'relation[0].reverse: "children" {RELATION_TAKEN}'
    )
    assert (
        failure('reverse = "blocks"', 'reverse = "parent"')
        == f'relation[0].reverse: "children" {RELATION_TAKEN}'
    )
    assert (
        failure('reverse = "blocks"', 'reverse = "blocked_by"')
        == f'relation[1].reverse: "blocked_by" {RELATION_TAKEN}'
    )


def test_references_between_parts_must_resolve() -> None:
    assert (
        failure('default_kind = "task"', 'default_kind = "chore"')
        == 'default_kind: no kind is called "chore"'
    )
    assert (
        failure('next = ["slice"]', 'next = ["slicing"]')
        == 'stage[2].next[0]: no stage is called "slicing"'
    )
    assert (
        failure(
            'order = ["method", "status", "parent"]',
            'order = ["method", "focus"]',
        )
        == 'kind[2].order[1]: "focus" is not a field or relation of "decision"'
    )
    assert (
        failure('default = "normal"', 'default = "meh"')
        == 'field[0].default: "meh" is not one of low, normal, high, urgent'
    )


def test_a_field_role_is_known_held_once_and_of_its_type() -> None:
    assert (
        failure('role = "labels"', 'role = "tags"')
        == "field[1]: role: Input should be 'labels', 'branch' or 'created'"
    )
    assert (
        failure('role = "created"', 'role = "branch"')
        == 'field[3].role: a field with the role "branch" has type text'
    )
    assert (
        failure(
            'name = "created"\ntype = "time"\nrole = "created"',
            'name = "created"\ntype = "text"\nrole = "branch"',
        )
        == 'field[3].role: field[2] also has the role "branch"'
    )


def test_a_kind_field_cannot_hold_a_role_a_flow_field_holds() -> None:
    assert (
        failure(
            'fields = [{ name = "focus", type = "enum", values = ["code", "design"] }]',
            'fields = [{ name = "tags", type = "texts", role = "labels" }]',
        )
        == 'kind[3].fields[0].role: field[1] also has the role "labels"'
    )


def test_problems_with_the_file_itself_are_prefixed() -> None:
    assert load("default_kind = ") == Refused(
        "flow: invalid TOML at line 1, column 16"
    )
    assert load("") == Refused("flow: default_kind: Field required")
    assert load('default_kind = "task"\nextra = 1\n') == Refused(
        "flow: extra: Extra inputs are not permitted"
    )
    assert isinstance(load('default_kind = "task"\nstatus = ["x"]\n'), Refused)


def test_decoded_reads_a_table_already_parsed() -> None:
    assert decoded({"default_kind": 3}) == Refused(
        "flow: default_kind: Input should be a valid string"
    )


def test_a_project_board_lists_statuses_and_needs_every_role() -> None:
    entries = [
        {"name": name, "role": role}
        for name, role in (
            ("a", "idle"),
            ("b", "startable"),
            ("c", "active"),
            ("d", "review"),
            ("e", "terminal"),
            ("f", "dropped"),
        )
    ]
    board = project_board(entries)
    assert isinstance(board, FrozenList)
    assert [status.name for status in board] == list("abcdef")
    assert project_board(entries[:5]) == Refused(
        'status: no status has the role "dropped"'
    )
    assert project_board([*entries, {"name": "a", "role": "idle"}]) == Refused(
        'status[6].name: another status is also called "a"'
    )
    assert project_board([
        {"name": "a", "role": "idle", "colour": 1}
    ]) == Refused(
        "status[0]: colour: Input should be 'gray', 'blue', 'green', 'yellow', 'orange', 'red', 'pink' or 'purple'"
    )


def test_a_datum_is_admitted_by_a_field_type_that_takes_it() -> None:
    flow = loaded()
    priority = next(iter(flow.fields))
    assert admitted(priority.value, Text("high")) is None
    assert admitted(priority.value, Text("meh")) == Refused(
        '"meh" is not one of low, normal, high, urgent'
    )
    assert admitted(priority.value, Bool(flag=True)) == Refused(
        "is not one of low, normal, high, urgent"
    )
    labels = flow.field("task", "labels")
    branch = flow.field("task", "branch")
    created = flow.field("task", "created")
    assert labels is not None
    assert branch is not None
    assert created is not None
    assert admitted(labels.value, Texts(FrozenList())) is None
    assert admitted(labels.value, Text("a")) == Refused("is not a list of text")
    assert admitted(created.value, Text("2026")) is None
    assert admitted(created.value, Bool(flag=True)) == Refused("is not a time")
    assert admitted(branch.value, Texts(FrozenList())) == Refused("is not text")
    assert [type_word(field.value) for field in flow.fields_of("task")] == [
        "enum",
        "texts",
        "text",
        "time",
        "text",
    ]


def test_a_bool_type_takes_only_a_bool() -> None:
    flow = with_flag()
    assert isinstance(flow, Flow)
    flag = flow.field("task", "flag")
    assert flag is not None
    assert type_word(flag.value) == "bool"
    assert admitted(flag.value, Bool(flag=False)) is None
    assert admitted(flag.value, Text("x")) == Refused("is not true or false")


@pytest.mark.parametrize(
    ("moment", "text"),
    [
        (datetime(2026, 11, 22, tzinfo=UTC), "2026-11-22T00:00:00Z"),
        (
            datetime(2026, 11, 22, 1, 2, 3, 500000, tzinfo=UTC),
            "2026-11-22T01:02:03.5Z",
        ),
        (datetime.fromisoformat("2026-11-22T01:02:03"), "2026-11-22T01:02:03"),
        (
            datetime(
                2026, 11, 22, 1, 2, 3, tzinfo=timezone(timedelta(hours=2))
            ),
            "2026-11-22T01:02:03+02:00",
        ),
        (
            datetime(
                2026,
                11,
                22,
                1,
                2,
                3,
                tzinfo=timezone(-timedelta(hours=5, minutes=30)),
            ),
            "2026-11-22T01:02:03-05:30",
        ),
        (date(2026, 11, 22), "2026-11-22"),
        (time(10, 12), "10:12:00"),
        (time(10, 12, 0, 120000), "10:12:00.12"),
    ],
)
def test_a_time_is_written_as_toml_writes_it(
    moment: datetime | date | time, text: str
) -> None:
    assert toml_time(moment) == text


def test_a_name_in_a_problem_is_written_with_rust_debug_escapes() -> None:
    assert (
        failure('default_kind = "task"', 'default_kind = "a\\"b\\u0007"')
        == 'default_kind: no kind is called "a\\"b\\u{7}"'
    )
