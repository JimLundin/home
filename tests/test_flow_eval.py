from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
lazy from collections.abc import Sequence

from hypothesis import given
from hypothesis import strategies as st
from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.eval import Failure, Move, Step, holds
from home.core.flow.root import load
from home.core.flow.vocabulary import (
    Flow,
    Literal,
    LiteralBool,
    LiteralText,
    Predicate,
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
    PredicateTo,
    Quantifier,
    Role,
)
from home.core.ids import ProjectId
from home.core.issue.model import Datum, Issue, Section, Text, Texts
from home.core.issue_ids import IssueId, IssueKey

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

ONE = ProjectId("000001")

TWO = ProjectId("000002")


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def key(name: str) -> IssueKey:
    return IssueKey(ONE, IssueId(name))


def step(via: str, name: str) -> Step:
    return Step(via, IssueId(name))


def terminal() -> Predicate:
    return PredicateStatusRole(Role.TERMINAL)


def issue(name: str, kind: str, status: str) -> Issue:
    return Issue(
        IssueId(name),
        ONE,
        None,
        name,
        kind,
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


def linked(source: Issue, relation: str, ids: Sequence[str]) -> Issue:
    return replace(
        source,
        links=FrozenOrderedDict([
            *source.links.items(),
            (relation, FrozenList(key(target) for target in ids)),
        ]),
    )


def with_field(source: Issue, name: str, datum: Datum) -> Issue:
    return replace(
        source,
        fields=FrozenOrderedDict([*source.fields.items(), (name, datum)]),
    )


def among(*issues: Issue) -> FrozenList[Issue]:
    return FrozenList(issues)


def rule(declared: Flow, index: int) -> Predicate:
    found = next(islice(declared.rules, index, None), None)
    assert found is not None
    return found.require


def test_a_done_spec_needs_a_done_design_review_among_its_children() -> None:
    declared = flow()
    spec = issue("spec", "spec", "done")
    review = with_field(
        linked(issue("review", "review", "active"), "parent", ("spec",)),
        "focus",
        Text("design"),
    )
    assert holds(
        declared, among(spec, review), spec, Move(), rule(declared, 0)
    ) == Failure(
        terminal(), IssueId("review"), FrozenList((step("children", "review"),))
    )
    finished = replace(review, status="done")
    assert (
        holds(declared, among(spec, finished), spec, Move(), rule(declared, 0))
        is None
    )
    assert holds(
        declared, among(spec), spec, Move(), rule(declared, 0)
    ) == Failure(rule(declared, 0), IssueId("spec"), FrozenList())


def test_blocking_holds_until_every_blocker_is_built_and_ends_on_a_cycle() -> (
    None
):
    declared = flow()
    one = linked(issue("one", "task", "active"), "blocked_by", ("two",))
    two = linked(issue("two", "task", "open"), "blocked_by", ("one",))
    standing = Move(one, one)
    assert holds(
        declared, among(one, two), one, standing, rule(declared, 1)
    ) == Failure(
        PredicateStatusRole(Role.REVIEW),
        IssueId("two"),
        FrozenList((step("blocked_by", "two"),)),
    )


def test_a_relation_reaches_the_issue_of_its_own_project_with_that_id() -> None:
    declared = flow()
    one = linked(issue("one", "task", "active"), "blocked_by", ("two",))
    elsewhere = replace(issue("two", "task", "open"), project=TWO)
    assert (
        holds(
            declared,
            among(one, elsewhere),
            one,
            Move(one, one),
            rule(declared, 1),
        )
        is None
    )


def test_a_move_is_weighed_from_and_to() -> None:
    declared = flow()
    before = replace(issue("spec", "spec", "open"), stage="spec")
    after = replace(before, stage="slice")
    leaving = PredicateAll(
        FrozenList((
            PredicateFrom(PredicateStage("spec")),
            PredicateTo(PredicateStage("slice")),
        ))
    )
    assert holds(declared, among(), after, Move(before, after), leaving) is None
    assert holds(declared, among(), after, Move(), leaving) == Failure(
        PredicateFrom(PredicateStage("spec")), IssueId("spec"), FrozenList()
    )


def test_a_move_side_that_is_missing_fails_the_move_predicate() -> None:
    declared = flow()
    task = issue("task", "task", "open")
    entering = PredicateTo(PredicateKind("task"))
    assert holds(declared, among(), task, Move(to=task), entering) is None
    assert holds(
        declared, among(), task, Move(from_=task), entering
    ) == Failure(entering, task.id, FrozenList())


def test_a_field_left_out_has_its_default() -> None:
    declared = flow()
    task = issue("task", "task", "open")
    normal = PredicateField("priority", LiteralText("normal"))
    assert holds(declared, among(), task, Move(), normal) is None


def test_a_bool_time_or_text_default_matches_on_its_typed_value() -> None:
    typed = load(
        FLOW_TEXT.replace(
            "[[kind]]",
            '[[field]]\nname = "flagged"\ntype = "bool"\ndefault = true\n\n[[field]]\nname = "due"\ntype = "time"\ndefault = 2026-11-22T00:00:00Z\n\n[[field]]\nname = "note"\ntype = "text"\ndefault = "none"\n\n[[kind]]',
            1,
        )
    )
    assert isinstance(typed, Flow)
    task = issue("task", "task", "open")
    cases: list[tuple[str, Literal, bool]] = [
        ("flagged", LiteralBool(value=True), True),
        ("flagged", LiteralBool(value=False), False),
        ("due", LiteralText("2026-11-22T00:00:00Z"), True),
        ("due", LiteralText("2026-11-23T00:00:00Z"), False),
        ("note", LiteralText("none"), True),
        ("note", LiteralText("true"), False),
    ]
    for name, value, meets in cases:
        predicate = PredicateField(name, value)
        outcome = holds(typed, among(), task, Move(), predicate)
        assert (outcome is None) is meets, predicate


def test_a_texts_field_matches_a_text_it_contains() -> None:
    declared = flow()
    labelled = with_field(
        issue("task", "task", "open"), "labels", Texts(FrozenList(("a", "b")))
    )
    assert (
        holds(
            declared,
            among(),
            labelled,
            Move(),
            PredicateField("labels", LiteralText("b")),
        )
        is None
    )
    assert holds(
        declared,
        among(),
        labelled,
        Move(),
        PredicateField("labels", LiteralText("c")),
    ) == Failure(
        PredicateField("labels", LiteralText("c")), labelled.id, FrozenList()
    )


def test_every_quantifier_reports_what_it_reached() -> None:
    declared = flow()
    spec = issue("spec", "spec", "open")
    done = linked(issue("done", "task", "done"), "parent", ("spec",))
    open_ = linked(issue("open", "task", "open"), "parent", ("spec",))
    graph = among(spec, done, open_)

    def across(quantifier: Quantifier) -> Predicate:
        return PredicateAcross(quantifier, "children", terminal())

    assert holds(declared, graph, spec, Move(), across(Quantifier.ANY)) is None
    assert holds(declared, graph, spec, Move(), across(Quantifier.ALL)) == (
        Failure(terminal(), open_.id, FrozenList((step("children", "open"),)))
    )
    assert holds(declared, graph, spec, Move(), across(Quantifier.NONE)) == (
        Failure(
            PredicateNot(terminal()),
            done.id,
            FrozenList((step("children", "done"),)),
        )
    )
    assert (
        holds(declared, among(spec), spec, Move(), across(Quantifier.NONE))
        is None
    )
    assert (
        holds(declared, among(spec), spec, Move(), across(Quantifier.ALL))
        is None
    )


def test_a_relation_that_is_not_declared_reaches_nothing() -> None:
    declared = flow()
    task = issue("task", "task", "open")
    across = PredicateAcross(Quantifier.ANY, "nowhere", terminal())
    assert holds(declared, among(task), task, Move(), across) == Failure(
        across, task.id, FrozenList()
    )


def test_an_any_of_nothing_fails_and_an_all_of_nothing_holds() -> None:
    declared = flow()
    task = issue("task", "task", "open")
    nothing = PredicateAny(FrozenList())
    assert holds(declared, among(), task, Move(), nothing) == Failure(
        nothing, task.id, FrozenList()
    )
    assert (
        holds(declared, among(), task, Move(), PredicateAll(FrozenList()))
        is None
    )


def test_a_not_fails_where_its_inner_holds() -> None:
    declared = flow()
    task = issue("task", "task", "open")
    negated = PredicateNot(PredicateKind("task"))
    assert holds(declared, among(), task, Move(), negated) == Failure(
        negated, task.id, FrozenList()
    )
    assert (
        holds(
            declared, among(), task, Move(), PredicateNot(PredicateKind("bug"))
        )
        is None
    )


def test_has_reads_the_stage_fields_and_non_empty_links() -> None:
    declared = flow()
    staged = replace(issue("task", "task", "open"), stage="build")
    linked_task = linked(staged, "blocked_by", ("other",))
    empty = linked(issue("bare", "task", "open"), "blocked_by", ())
    assert (
        holds(declared, among(), staged, Move(), PredicateHas("stage")) is None
    )
    assert (
        holds(
            declared, among(), linked_task, Move(), PredicateHas("blocked_by")
        )
        is None
    )
    assert holds(
        declared, among(), empty, Move(), PredicateHas("blocked_by")
    ) == Failure(PredicateHas("blocked_by"), empty.id, FrozenList())
    assert (
        holds(
            declared,
            among(),
            with_field(empty, "priority", Text("low")),
            Move(),
            PredicateHas("priority"),
        )
        is None
    )
    assert holds(
        declared, among(), empty, Move(), PredicateHas("stage")
    ) == Failure(PredicateHas("stage"), empty.id, FrozenList())


def test_has_section_reads_the_headings() -> None:
    declared = flow()
    answered = replace(
        issue("decision", "decision", "done"),
        sections=FrozenList((Section("Answer", "yes"),)),
    )
    present = PredicateHasSection("Answer")
    assert holds(declared, among(), answered, Move(), present) is None
    assert holds(
        declared,
        among(),
        issue("decision", "decision", "done"),
        Move(),
        present,
    ) == Failure(present, IssueId("decision"), FrozenList())


IDS = ("i0", "i1", "i2", "i3", "i4")

KINDS = ("spec", "task", "decision", "review", "bug")

STATUSES = ("open", "ready", "active", "review", "done", "dropped")

STAGES = ("intake", "shape", "spec", "slice", "build", "review", "land")

HEADINGS = ("What", "Answer", "Findings")


@dataclass(frozen=True, slots=True)
class Drawn:
    kind: str
    status: str
    stage: str | None
    priority: str | None
    focus: str | None
    parent: str | None
    blockers: Sequence[str]
    headings: Sequence[str]


def built(drawn: Drawn, name: str) -> Issue:
    fields = FrozenOrderedDict(
        (word, Text(value))
        for word, value in (
            ("priority", drawn.priority),
            ("focus", drawn.focus),
        )
        if value is not None
    )
    parents = (
        (("parent", FrozenList((key(drawn.parent),))),)
        if drawn.parent is not None
        else ()
    )
    return replace(
        issue(name, drawn.kind, drawn.status),
        stage=drawn.stage,
        fields=fields,
        links=FrozenOrderedDict([
            *parents,
            (
                "blocked_by",
                FrozenList(key(target) for target in drawn.blockers),
            ),
        ]),
        sections=FrozenList(Section(heading, "") for heading in drawn.headings),
    )


def one_of(words: Sequence[str]) -> st.SearchStrategy[str]:
    return st.sampled_from(words)


DRAWN = st.builds(
    Drawn,
    one_of(KINDS),
    one_of(STATUSES),
    st.none() | one_of(STAGES),
    st.none() | one_of(("low", "normal", "high")),
    st.none() | one_of(("code", "design")),
    st.none() | one_of(IDS),
    st.lists(one_of(IDS), max_size=2),
    st.lists(one_of(HEADINGS), max_size=2),
)


def field_atom(name: str, word: str) -> Predicate:
    return PredicateField(name, LiteralText(word))


ATOMS = st.one_of(
    one_of(KINDS).map(PredicateKind),
    one_of(STAGES).map(PredicateStage),
    st.sampled_from(list(Role)).map(PredicateStatusRole),
    st.builds(
        field_atom,
        one_of(("priority", "focus")),
        one_of(("normal", "high", "design", "code")),
    ),
    one_of(("parent", "blocked_by", "stage", "priority", "focus")).map(
        PredicateHas
    ),
    one_of(("What", "Answer")).map(PredicateHasSection),
)


def compose(
    inner: st.SearchStrategy[Predicate],
) -> st.SearchStrategy[Predicate]:
    return st.one_of(
        st.lists(inner, max_size=2).map(
            lambda parts: PredicateAll(FrozenList(parts))
        ),
        st.lists(inner, max_size=2).map(
            lambda parts: PredicateAny(FrozenList(parts))
        ),
        inner.map(PredicateNot),
        inner.map(PredicateFrom),
        inner.map(PredicateTo),
        st.builds(
            PredicateAcross,
            st.sampled_from(list(Quantifier)),
            one_of(("parent", "children", "blocked_by", "blocks")),
            inner,
        ),
    )


PREDICATES = st.recursive(ATOMS, compose, max_leaves=8)


def datum_of(declared: Flow, subject: Issue, name: str) -> Datum | None:
    field = declared.field(subject.kind, name)
    return subject.fields.get(
        name, field.default if field is not None else None
    )


def reference_atom(declared: Flow, subject: Issue, atom: Predicate) -> bool:
    match atom:
        case PredicateKind(kind):
            return subject.kind == kind
        case PredicateStage(stage):
            return subject.stage == stage
        case PredicateStatusRole(role):
            return declared.role(subject) == role
        case PredicateField(name, LiteralText(wanted)):
            return datum_of(declared, subject, name) == Text(wanted)
        case _:
            return reference_presence(subject, atom)


def reference_presence(subject: Issue, atom: Predicate) -> bool:
    match atom:
        case PredicateHas(name):
            return (
                (name == "stage" and subject.stage is not None)
                or name in subject.fields
                or bool(subject.links.get(name))
            )
        case PredicateHasSection(heading):
            return any(had.heading == heading for had in subject.sections)
        case _:
            return False


def reference_across(
    declared: Flow,
    graph: FrozenList[Issue],
    subject: Issue,
    moving: Move,
    predicate: PredicateAcross,
) -> bool:
    verdicts = [
        reference_holds(declared, graph, target, moving, predicate.condition)
        for target in reaching(declared, graph, subject, predicate.via)
    ]
    match predicate.quantifier:
        case Quantifier.ANY:
            return any(verdicts)
        case Quantifier.ALL:
            return all(verdicts)
        case Quantifier.NONE:
            return not any(verdicts)


def reference_holds(
    declared: Flow,
    graph: FrozenList[Issue],
    subject: Issue,
    moving: Move,
    predicate: Predicate,
) -> bool:
    def sub(other: Issue, inner: Predicate) -> bool:
        return reference_holds(declared, graph, other, moving, inner)

    match predicate:
        case PredicateFrom(inner) | PredicateTo(inner):
            side = (
                moving.from_
                if isinstance(predicate, PredicateFrom)
                else moving.to
            )
            return side is not None and sub(side, inner)
        case PredicateAll(parts):
            return all(sub(subject, part) for part in parts)
        case PredicateAny(parts):
            return any(sub(subject, part) for part in parts)
        case PredicateNot(inner):
            return not sub(subject, inner)
        case PredicateAcross():
            return reference_across(declared, graph, subject, moving, predicate)
        case _:
            return reference_atom(declared, subject, predicate)


def reaching(
    declared: Flow, graph: FrozenList[Issue], subject: Issue, via: str
) -> list[Issue]:
    found = declared.relation(via)
    if found is None:
        return []
    relation, reverse = found
    return [
        other
        for other in graph
        if (
            IssueKey(subject.project, subject.id)
            in other.links.get(relation.name, ())
            if reverse
            else IssueKey(other.project, other.id)
            in subject.links.get(relation.name, ())
        )
    ]


@given(
    drawn=st.lists(DRAWN, min_size=1, max_size=len(IDS)),
    predicate=PREDICATES,
    at=st.integers(min_value=0, max_value=len(IDS) - 1),
    weighed=st.booleans(),
)
def test_evaluation_agrees_with_the_meaning_and_explains_each_failure(
    *, drawn: Sequence[Drawn], predicate: Predicate, at: int, weighed: bool
) -> None:
    declared = flow()
    graph = FrozenList(map(built, drawn, IDS, strict=False))
    subject = next(islice(graph, at % len(graph), None))
    first = next(iter(graph))
    moving = Move(first, subject) if weighed else Move()
    evaluated = holds(declared, graph, subject, moving, predicate)
    assert (evaluated is None) is reference_holds(
        declared, graph, subject, moving, predicate
    )
    if evaluated is not None:
        failed = next(
            (other for other in graph if other.id == evaluated.issue), None
        )
        assert failed is not None
        assert not reference_holds(
            declared, graph, failed, moving, evaluated.predicate
        )
        for reached in evaluated.path:
            assert declared.relation(reached.via) is not None
            assert any(other.id == reached.issue for other in graph)
