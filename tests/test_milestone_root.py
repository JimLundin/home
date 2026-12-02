from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.root import load
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.model import Datum, Issue, Text
from home.core.issue_ids import IssueId, IssueKey
from home.core.milestone.root import (
    AskedClose,
    AskedList,
    AskedNew,
    AskedShow,
    Due,
    Kept,
    Milestone,
    Record,
    State,
    Tally,
    asked,
    closed,
    due_parse,
    followed,
    listing_of,
    listing_wire,
    milestone_wire,
    named,
    opened,
    ordered,
    own,
)
from home.core.refusal import Refused

DUE = Due(2026, 12, 1)

BETA = Milestone("Beta", None, State.OPEN, "")

ALPHA = Milestone("Alpha", Due(2026, 1, 5), State.OPEN, "First.")

GAMMA = Milestone("Gamma", Due(2026, 1, 5), State.CLOSED, "")


def test_a_due_date_is_a_day_of_the_calendar_written_yyyy_mm_dd() -> None:
    parsed = due_parse("2026-12-01")
    assert parsed == DUE
    assert str(DUE) == "2026-12-01"
    for wrong in (
        "2026-02-30",
        "2026-13-01",
        "2026-1-01",
        "26-12-01",
        "soon",
        "2026-12-01-01",
        "2026-00-10",
        "2026-12-00",
        "\uff12026-12-01",
    ):
        assert due_parse(wrong) is None, wrong
    assert due_parse("2024-02-29") == Due(2024, 2, 29)
    assert due_parse("2025-02-29") is None
    assert due_parse("0000-01-01") is None


def test_milestones_are_ordered_by_due_date_then_title() -> None:
    records = FrozenList((
        Record("c", BETA),
        Record("b", GAMMA),
        Record("a", ALPHA),
    ))
    assert [record.key for record in ordered(records)] == ["a", "b", "c"]


def test_a_listing_pairs_each_milestone_with_its_tally() -> None:
    records = FrozenList((Record("c", BETA), Record("a", ALPHA)))
    tallies = FrozenOrderedDict({"Alpha": Tally(2, 1)})
    listing = listing_of(records, tallies)
    assert [
        (entry.milestone.title, entry.tally) for entry in listing.milestones
    ] == [("Alpha", Tally(2, 1)), ("Beta", Tally())]
    assert listing_wire(listing).model_dump_json() == (
        '{"milestones":[{"title":"Alpha","due":"2026-01-05","state":"open",'
        '"description":"First.","open":2,"closed":1},{"title":"Beta","due":null,'
        '"state":"open","description":"","open":0,"closed":0}]}'
    )


def test_a_milestone_is_printed_without_its_tally() -> None:
    assert milestone_wire(ALPHA).model_dump_json() == (
        '{"title":"Alpha","due":"2026-01-05","state":"open","description":"First."}'
    )


def test_a_milestone_command_is_parsed_or_answered_with_its_usage() -> None:
    assert asked(["issue", "list"]) is None
    assert asked(["milestone", "list", "p"]) == AskedList("p")
    assert asked(["milestone", "list"]) == Refused(
        "home milestone list <project>"
    )
    assert asked(["milestone", "bogus"]) == Refused(
        "home milestone list <project>"
    )
    assert asked(["milestone", "show", "p", "t"]) == AskedShow("p", "t")
    assert asked(["milestone", "show", "p"]) == Refused(
        "home milestone show <project> <title>"
    )
    assert asked(["milestone", "close", "p", "t"]) == AskedClose("p", "t")
    assert asked(["milestone", "close", "p"]) == Refused(
        "home milestone close <project> <title>"
    )
    assert asked(["milestone", "close", "p", "t", "done"]) == Refused(
        "home milestone close <project> <title>"
    )


def test_a_new_milestone_takes_a_due_date_and_a_file_once_each() -> None:
    usage = Refused(
        "home milestone new <project> <title> [due=<YYYY-MM-DD>] [--file <path>]"
    )
    assert asked(["milestone", "new", "p", "t"]) == AskedNew(
        "p", "t", None, None
    )
    assert asked([
        "milestone",
        "new",
        "p",
        "t",
        "due=2026-12-01",
        "--file",
        "f.md",
    ]) == AskedNew("p", "t", DUE, "f.md")
    assert asked([
        "milestone",
        "new",
        "p",
        "t",
        "--file",
        "f",
        "due=2026-12-01",
    ]) == (AskedNew("p", "t", DUE, "f"))
    for wrong in (
        ["milestone", "new", "p", ""],
        ["milestone", "new", "p"],
        ["milestone", "new", "p", "t", "due=soon"],
        ["milestone", "new", "p", "t", "due=2026-12-01", "due=2026-12-02"],
        ["milestone", "new", "p", "t", "--file", "a", "--file", "b"],
        ["milestone", "new", "p", "t", "--file"],
        ["milestone", "new", "p", "t", "extra"],
    ):
        assert asked(wrong) == usage, wrong


def test_opening_trims_the_title_and_refuses_a_duplicate() -> None:
    held = FrozenList((Record("a", ALPHA),))
    assert opened("p", held, "  Beta  ", DUE, "text \n\n") == Milestone(
        "Beta", DUE, State.OPEN, "text"
    )
    assert opened("p", held, " Alpha", None, "") == Refused(
        'p already has a milestone "Alpha"'
    )


def test_a_milestone_is_found_by_title_or_the_known_ones_are_listed() -> None:
    held = FrozenList((Record("b", BETA), Record("a", ALPHA)))
    assert named("p", held, "Beta") == Record("b", BETA)
    assert named("p", held, "Nope") == Refused(
        'p has no milestone "Nope"; its milestones are "Alpha", "Beta"'
    )
    assert named("p", FrozenList(), "Nope") == Refused(
        'p has no milestones, so none is "Nope"'
    )


def test_closing_changes_the_state_once() -> None:
    record = Record("a", ALPHA)
    shut = closed(record)
    assert shut == Record(
        "a", Milestone("Alpha", Due(2026, 1, 5), State.CLOSED, "First.")
    )
    assert isinstance(shut, Record)
    assert closed(shut) == Refused('milestone "Alpha" is already closed')


def test_a_kept_milestone_set_is_either_records_or_a_reason() -> None:
    project = ProjectId("abc234")
    assert Kept(project, FrozenList()).milestones == FrozenList()
    assert Kept(project, Refused("no")).milestones == Refused("no")


FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("hme000")


NO_FIELDS: FrozenList[tuple[str, Datum]] = FrozenList()

NO_LINKS: FrozenList[tuple[str, FrozenList[IssueKey]]] = FrozenList()


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def issue(
    kind: str,
    fields: FrozenList[tuple[str, Datum]] = NO_FIELDS,
    links: FrozenList[tuple[str, FrozenList[IssueKey]]] = NO_LINKS,
) -> Issue:
    return Issue(
        IssueId("0tm7zx0a"),
        PROJECT,
        None,
        "T",
        kind,
        "open",
        None,
        FrozenOrderedDict(fields),
        FrozenOrderedDict(links),
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
    )


def test_an_issue_owns_the_milestone_its_field_names() -> None:
    named_field = FrozenList((("milestone", Text(" Beta ")),))
    assert own(issue("task", named_field)) == "Beta"
    assert own(issue("task", FrozenList((("milestone", Text("  ")),)))) is None
    assert own(issue("task")) is None


def test_an_issue_follows_the_first_target_of_a_hierarchy_relation() -> None:
    parent = IssueKey(PROJECT, IssueId("0tm7zt00"))
    other = IssueKey(PROJECT, IssueId("0tm7zt01"))
    child = issue(
        "task", links=FrozenList((("parent", FrozenList((parent, other))),))
    )
    assert followed(flow(), child) == parent
    assert followed(flow(), issue("task")) is None
    blocked = issue(
        "task", links=FrozenList((("blocked_by", FrozenList((other,))),))
    )
    assert followed(flow(), blocked) is None
    empty = issue("task", links=FrozenList((("parent", FrozenList()),)))
    assert followed(flow(), empty) is None
