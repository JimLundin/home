from dataclasses import replace

from ordered import FrozenList, FrozenOrderedDict

from home.core.issue.native import (
    AddLabel,
    Board,
    Body,
    Close,
    IssueType,
    Milestone,
    NativeIssue,
    RemoveLabel,
    Reopen,
    Title,
    holds,
    labelled,
    revision,
    undone,
)

START = NativeIssue(
    "title",
    "Bug",
    "body",
    FrozenList(("b", "A")),
    open=True,
    reason=None,
    board=FrozenOrderedDict({"status": "todo"}),
    milestone="m1",
)

BARE = NativeIssue("t", None, "b", FrozenList(), open=True, reason=None)


def test_a_revision_ignores_label_order_and_differs_by_content() -> None:
    reordered = replace(START, labels=FrozenList(("A", "b")))
    assert revision(START) == revision(reordered)
    assert len(revision(START)) == 64
    closed = replace(START, open=False, reason="done")
    assert revision(closed) != revision(START)
    assert revision(replace(START, milestone=None)) != revision(START)


def test_a_revision_tells_a_missing_type_from_an_empty_one() -> None:
    assert revision(BARE) != revision(replace(BARE, issue_type=""))


def test_a_label_is_found_in_any_case() -> None:
    assert labelled(START, "a")
    assert not labelled(START, "c")


def test_a_write_holds_when_the_issue_shows_its_result() -> None:
    assert not holds(Title("title", "other"), START)
    assert holds(Title("x", "title"), START)
    assert holds(Body("x", "body"), START)
    assert holds(Reopen(None), START)
    assert not holds(Close("r", None), START)
    assert holds(IssueType(None, "bug"), START)
    assert not holds(IssueType(None, "task"), BARE)
    assert holds(Board("status", None, "todo"), START)
    assert not holds(Board("other", None, "todo"), START)
    assert holds(Milestone(None, "m1"), START)
    assert not holds(Milestone(None, None), START)
    assert holds(RemoveLabel("c"), START)
    assert holds(AddLabel("B"), START)


def test_undoing_a_write_restores_the_field_it_changed() -> None:
    assert undone(AddLabel("a"), START).labels == FrozenList(("b",))
    assert undone(RemoveLabel("z"), START).labels == FrozenList(("b", "A", "z"))
    assert undone(Title("old", "title"), START).title == "old"
    assert undone(Body("old", "body"), START).body == "old"
    closed = undone(Close("done", "was"), START)
    assert closed.open
    assert closed.reason == "was"
    reopened = undone(Reopen("why"), START)
    assert not reopened.open
    assert reopened.reason == "why"
    assert undone(IssueType(None, "Bug"), START).issue_type is None
    assert undone(Milestone(None, "m1"), START).milestone is None
    assert undone(Board("status", "doing", "todo"), START).board == (
        FrozenOrderedDict({"status": "doing"})
    )
    assert undone(Board("status", None, "todo"), START).board == (
        FrozenOrderedDict()
    )
    added = undone(Board("area", "ui", "x"), START).board
    assert list(added.items()) == [("area", "ui"), ("status", "todo")]
