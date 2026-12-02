from ordered import FrozenList

from home.core.skills import Plan, due, plan


def offered(*pairs: tuple[str, bool]) -> FrozenList[tuple[str, bool]]:
    return FrozenList(pairs)


def test_every_offered_skill_is_copied_into_an_empty_folder() -> None:
    assert plan(
        ".claude/skills",
        None,
        FrozenList(),
        offered(("b", True), ("a", True), ("notes", False)),
    ) == Plan(
        FrozenList(),
        FrozenList(("a", "b")),
        "a\nb\n",
        ".claude/skills: 2 skills from the home\n",
    )


def test_a_present_skill_that_was_not_listed_is_skipped() -> None:
    result = plan(
        "f", "b\n", FrozenList(("a", "b")), offered(("a", True), ("b", True))
    )
    assert result.copy == FrozenList(("b",))
    assert result.remove == FrozenList(("b",))
    assert result.said == (
        "skip a: f/a was not copied from the home\nf: 1 skills from the home\n"
    )


def test_a_listing_names_only_plain_names() -> None:
    listing = " a \r\n\n.\n..\nx/y\nx\\y\nb"
    assert plan("f", listing, FrozenList(), offered()).remove == FrozenList((
        "a",
        "b",
    ))


def test_a_skill_is_due_when_the_head_moved_and_a_user_is_known() -> None:
    assert due("me", "new", "old") == ("me", "new")
    assert due("me", "same", "same") is None
    assert due("me", None, "old") is None
    assert due(None, "new", None) is None
    assert due("me", "new", None) == ("me", "new")
