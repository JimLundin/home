import itertools
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict, FrozenOrderedSet

from home.core.clock import UnixMillis
from home.core.flow.graph import (
    Graph,
    HeldAll,
    HeldExcept,
    HeldNone,
    Problem,
    Record,
    branch_of,
    observed,
    read,
    start_branch,
    validate,
)
from home.core.flow.root import load
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.model import Datum, Issue, Text, Texts
from home.core.issue_ids import IssueId, IssueKey

FLOW_TEXT = (
    Path(__file__).parent.parent / "tests/fixtures/flow.toml"
).read_text()

SPEC = "10"

TASK = "22"

DECISION = "21"

HOME = ProjectId("hme000")

CONDUCTOR = ProjectId("cnd000")

type Found = tuple[str, str | None, str]


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def keyed(project: ProjectId, name: str) -> IssueKey:
    return IssueKey(project, IssueId(name))


def issue(
    project: ProjectId,
    name: str,
    kind: str = "task",
    *,
    fields: Sequence[tuple[str, Datum]] = (),
    links: Sequence[tuple[str, Sequence[IssueKey]]] = (),
) -> Issue:
    return Issue(
        IssueId(name),
        project,
        None,
        name,
        kind,
        "open",
        None,
        FrozenOrderedDict(fields),
        FrozenOrderedDict(
            ((relation, FrozenList(targets)) for relation, targets in links)
        ),
        "",
        FrozenList(),
        FrozenList(),
        "",
    )


def spec() -> Issue:
    return replace(issue(CONDUCTOR, SPEC, "spec"), status="active")


def graph_of(*records: Record) -> Graph:
    return read(flow(), FrozenList(records))


def problems(graph: Graph) -> list[Found]:
    return [
        (f"{found.project}/{found.record}", found.field, found.message)
        for found in graph.problems
    ]


def found(project: ProjectId, name: str, field: str, message: str) -> Found:
    return (f"{project}/{name}", field, message)


def test_a_valid_issue_has_no_problem() -> None:
    graph = graph_of(
        spec(),
        issue(
            CONDUCTOR,
            TASK,
            "task",
            links=(("parent", (keyed(CONDUCTOR, SPEC),)), ("blocked_by", ())),
        ),
    )
    assert problems(graph) == []
    assert [str(each.id) for each in graph.issues] == [SPEC, TASK]


def test_a_problem_says_what_is_wrong_after_the_field_that_causes_it() -> None:
    def at(field: str | None) -> Problem:
        return Problem(ProjectId("000000"), TASK, field, "is missing")

    assert str(at("title")) == "title: is missing"
    assert str(at(None)) == "is missing"


def test_a_target_that_is_no_issue_is_reported() -> None:
    graph = graph_of(
        issue(HOME, TASK, links=(("parent", (keyed(HOME, "nothing"),)),))
    )
    assert problems(graph) == [
        found(HOME, TASK, "parent", "nothing is no issue")
    ]


def test_a_reference_must_reach_an_issue_of_its_project_and_its_kind() -> None:
    crossing = graph_of(
        spec(), issue(HOME, TASK, links=(("parent", (keyed(HOME, SPEC),)),))
    )
    assert problems(crossing) == [
        found(HOME, TASK, "parent", f"{SPEC} is no issue")
    ]
    dangling = graph_of(
        issue(HOME, TASK, links=(("parent", (keyed(HOME, DECISION),)),))
    )
    assert problems(dangling) == [found(HOME, TASK, "parent", "21 is no issue")]
    wrong = graph_of(
        issue(HOME, DECISION, "decision"),
        issue(HOME, TASK, links=(("parent", (keyed(HOME, DECISION),)),)),
    )
    assert problems(wrong) == [
        found(
            HOME,
            TASK,
            "parent",
            f"{DECISION} is a decision, which parent can't point to",
        )
    ]


def test_a_reference_names_another_projects_issue_by_project_and_id() -> None:
    crossing = graph_of(
        spec(),
        issue(HOME, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),)),)),
    )
    assert problems(crossing) == []
    elsewhere = graph_of(
        spec(), issue(HOME, TASK, links=(("parent", (keyed(HOME, SPEC),)),))
    )
    assert problems(elsewhere) == [
        found(HOME, TASK, "parent", f"{SPEC} is no issue")
    ]
    foreign = graph_of(
        issue(HOME, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),)),))
    )
    assert problems(foreign) == [
        found(HOME, TASK, "parent", f"{SPEC} in {CONDUCTOR} is no issue")
    ]


def test_a_reference_to_an_issue_that_has_its_own_problem_is_left_to_it() -> (
    None
):
    broken = replace(spec(), status="in-progress")
    graph = graph_of(
        broken,
        issue(CONDUCTOR, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),)),)),
    )
    assert problems(graph) == [
        found(CONDUCTOR, SPEC, "status", 'no status is called "in-progress"')
    ]


def test_a_reference_to_an_unreadable_record_is_left_to_it() -> None:
    unreadable = Problem(CONDUCTOR, SPEC, None, "is not a record")
    graph = graph_of(
        unreadable,
        issue(CONDUCTOR, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),)),)),
    )
    assert graph.problems == FrozenList((unreadable,))


def test_a_reference_into_a_project_held_back_is_left_to_it() -> None:
    task = issue(HOME, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),)),))
    records = FrozenList((task,))
    held_back = observed(
        flow(), records, HeldExcept(FrozenOrderedSet((CONDUCTOR,)))
    )
    assert held_back.problems == FrozenList()
    assert problems(
        observed(flow(), records, HeldExcept(FrozenOrderedSet((HOME,))))
    ) == [found(HOME, TASK, "parent", f"{SPEC} in {CONDUCTOR} is no issue")]
    assert problems(observed(flow(), records, HeldAll())) == [
        found(HOME, TASK, "parent", f"{SPEC} in {CONDUCTOR} is no issue")
    ]


def test_a_reference_is_left_alone_when_no_project_is_held() -> None:
    task = issue(HOME, TASK, links=(("parent", (keyed(HOME, "nothing"),)),))
    graph = observed(flow(), FrozenList((task,)), HeldNone())
    assert graph.problems == FrozenList()


def test_a_long_chain_without_a_cycle_is_no_problem() -> None:
    names = [*(f"{number:08d}" for number in range(3000)), "zzzzzzzz"]
    chain = [
        issue(HOME, name, links=(("blocked_by", (keyed(HOME, following),)),))
        for name, following in itertools.pairwise(names)
    ]
    chain.append(issue(HOME, "zzzzzzzz"))
    assert graph_of(*chain).problems == FrozenList()


def test_a_cycle_where_the_relation_forbids_one_is_a_problem() -> None:
    one = issue(HOME, TASK, links=(("blocked_by", (keyed(HOME, DECISION),)),))
    other = issue(
        HOME,
        DECISION,
        "decision",
        links=(("blocked_by", (keyed(HOME, TASK),)),),
    )
    message = f"is part of a cycle: {DECISION} → {TASK} → {DECISION}"
    assert problems(graph_of(one, other)) == [
        found(HOME, member, "blocked_by", message)
        for member in (TASK, DECISION)
    ]


def test_a_chain_without_a_cycle_is_no_problem() -> None:
    first = issue(HOME, TASK, links=(("blocked_by", (keyed(HOME, DECISION),)),))
    second = issue(
        HOME,
        DECISION,
        "decision",
        links=(("blocked_by", (keyed(HOME, SPEC),)),),
    )
    third = issue(HOME, SPEC, "spec")
    assert problems(graph_of(first, second, third)) == []


def test_an_undeclared_key_or_value_is_a_problem_naming_its_field() -> None:
    cases: list[tuple[Issue, str, str]] = [
        (
            issue(HOME, TASK, fields=(("severity", Text("high")),)),
            "severity",
            'is not a field or relation of "task"',
        ),
        (
            issue(HOME, TASK, fields=(("priority", Text("someday")),)),
            "priority",
            '"someday" is not one of low, normal, high, urgent',
        ),
        (
            issue(
                HOME, TASK, links=(("parent", (keyed(CONDUCTOR, SPEC),) * 2),)
            ),
            "parent",
            "points to one issue, not a list",
        ),
        (
            issue(HOME, TASK, fields=(("focus", Text("design")),)),
            "focus",
            'is not a field or relation of "task"',
        ),
        (
            issue(HOME, TASK, links=(("sibling", ()),)),
            "sibling",
            'is not a field or relation of "task"',
        ),
        (
            issue(HOME, TASK, fields=(("labels", Text("home")),)),
            "labels",
            "is not a list of text",
        ),
    ]
    for each, field, message in cases:
        graph = graph_of(spec(), each)
        assert problems(graph) == [found(HOME, TASK, field, message)]


def test_an_unknown_kind_status_or_stage_is_a_problem() -> None:
    assert problems(graph_of(issue(HOME, TASK, "chore"))) == [
        found(HOME, TASK, "kind", 'no kind is called "chore"')
    ]
    assert problems(
        graph_of(replace(issue(HOME, TASK), status="in-progress"))
    ) == [found(HOME, TASK, "status", 'no status is called "in-progress"')]
    assert problems(graph_of(replace(issue(HOME, TASK), stage="nowhere"))) == [
        found(HOME, TASK, "stage", 'no stage is called "nowhere"')
    ]


def test_validate_names_the_first_problem_of_an_issue() -> None:
    declared = flow()
    assert validate(declared, issue(HOME, TASK)) is None
    first = validate(
        declared,
        issue(
            HOME,
            TASK,
            fields=(("severity", Text("high")),),
            links=(("sibling", ()),),
        ),
    )
    assert first == Problem(
        HOME, TASK, "severity", 'is not a field or relation of "task"'
    )
    assert (
        validate(
            declared,
            issue(
                HOME, TASK, fields=(("labels", Texts(FrozenList(("home",)))),)
            ),
        )
        is None
    )


def test_two_projects_can_each_hold_an_issue_with_one_id() -> None:
    graph = graph_of(issue(HOME, TASK), issue(CONDUCTOR, TASK))
    assert problems(graph) == []
    assert len(graph.issues) == 2


def test_issues_sharing_an_id_in_one_project_each_name_the_other() -> None:
    graph = graph_of(issue(HOME, TASK), issue(HOME, TASK, "bug"))
    message = f"is also the id of {HOME} {TASK}"
    assert problems(graph) == [
        found(HOME, TASK, "id", message),
        found(HOME, TASK, "id", message),
    ]


def test_a_problem_record_is_kept_in_the_graph_in_order() -> None:
    first = Problem(HOME, "one", None, "first")
    second = Problem(HOME, "two", "title", "second")
    graph = graph_of(first, issue(HOME, TASK), second)
    assert graph.problems == FrozenList((first, second))
    assert len(graph.issues) == 1


def test_creation_time_orders_issues_independently_of_their_identity() -> None:
    earlier = replace(issue(HOME, TASK), created=UnixMillis(1_735_689_600_000))
    later = replace(spec(), created=UnixMillis(1_795_000_000_000))
    undated = issue(HOME, DECISION, "decision")
    graph = graph_of(undated, later, earlier)
    assert [each.id for each in graph.issues] == [
        earlier.id,
        later.id,
        undated.id,
    ]


def test_issues_created_together_are_ordered_by_id() -> None:
    moment = UnixMillis(1_767_225_600_000)
    first = replace(issue(HOME, SPEC, "spec"), created=moment)
    second = replace(issue(HOME, TASK), created=moment)
    graph = graph_of(second, first)
    assert [each.id for each in graph.issues] == [first.id, second.id]


def test_an_issue_lands_on_the_branch_its_id_names_when_none_is_declared() -> (
    None
):
    assert branch_of(IssueId(TASK), None) == f"issue/{TASK}"
    assert branch_of(IssueId(TASK), "feature/x") == "feature/x"


def test_a_started_issue_branches_by_its_number_and_title() -> None:
    target = replace(issue(HOME, "146"), title="Fix: the  Flow's edge!")
    assert start_branch(flow(), target) == "issue/146-fix-the-flow-s-edge"
    assert start_branch(flow(), replace(target, title="!!!")) == "issue/146"
    long = start_branch(flow(), replace(target, title="word " * 20))
    assert long == f"issue/146-{'word-' * 7}word"
    declared = replace(
        target, fields=FrozenOrderedDict({"branch": Text("feature/x")})
    )
    assert start_branch(flow(), declared) == "feature/x"


def test_an_issue_id_that_is_a_ref_name_names_its_branch() -> None:
    assert branch_of(IssueId("146"), None) == "issue/146"


def test_an_issue_id_that_is_no_ref_name_has_a_bounded_digest_as_its_branch() -> (
    None
):
    identity = IssueId("https://tracker/~" * 30)
    branch = branch_of(identity, None)
    assert len(branch) == 70
    assert branch.startswith("issue/")
    assert all(digit in "0123456789abcdef" for digit in branch[6:])
    assert branch != branch_of(IssueId("other/1"), None)
    assert branch == f"issue/{sha256(identity.text.encode()).hexdigest()}"


def test_a_non_ascii_or_empty_id_follows_the_same_rule_as_rust_bytes() -> None:
    assert branch_of(IssueId("é"), None) == (
        f"issue/{sha256('é'.encode()).hexdigest()}"
    )
    assert branch_of(IssueId(""), None) == "issue/"
    assert branch_of(IssueId("a-b_c"), None) == "issue/a-b_c"
