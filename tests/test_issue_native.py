from dataclasses import replace

from ordered import FrozenList, FrozenOrderedDict

from home.core.issue.native import NativeIssue, labelled, revision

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
