from ordered import FrozenList

from home.core.issue.body import Body, body_given, body_new, body_of, footer
from home.core.issue.model import Section
from home.core.refusal import Refused

DOCUMENT = """
## Why

Because.

## Checklist
- [ ] one

## Notes
- anything
"""


def test_a_new_body_lists_its_sections() -> None:
    body = body_new(FrozenList(("Why", "How")))
    assert body.text() == "\n## Why\n\n## How\n\n"
    assert body.sections() == FrozenList((
        Section("Why", ""),
        Section("How", ""),
    ))


def test_text_is_read_back_as_the_lines_that_made_it() -> None:
    assert body_of(DOCUMENT).text() == DOCUMENT
    assert not body_of("").text()
    assert body_of("a\r\nb\r").text() == "a\nb\r\n"


def test_sections_are_read_by_heading() -> None:
    assert body_of(DOCUMENT).sections() == FrozenList((
        Section("Why", "Because."),
        Section("Checklist", "- [ ] one"),
        Section("Notes", "- anything"),
    ))
    assert body_of("intro\n\n## Why\nx\n## Empty\n").sections() == FrozenList((
        Section("", "intro"),
        Section("Why", "x"),
        Section("Empty", ""),
    ))
    assert body_of("\n\n").sections() == FrozenList()


def test_the_body_text_is_all_of_it() -> None:
    assert (
        body_of("intro\n\n## Why\nx\n## Notes\n- y\n").body_text()
        == "intro\n\n## Why\nx\n## Notes\n- y"
    )
    assert body_of("just this\n").body_text() == "just this"


def test_code_fences_hide_headings() -> None:
    body = body_of("intro\n```\n## Hidden\n```\n~~~\n## Hidden\n~~~\n")
    assert body.sections() == FrozenList((
        Section("", "intro\n```\n## Hidden\n```\n~~~\n## Hidden\n~~~"),
    ))


def test_a_longer_fence_is_closed_only_by_an_equal_or_longer_one() -> None:
    assert body_of("````\n```\n## A\n````\n## B\n").sections() == FrozenList((
        Section("", "````\n```\n## A\n````"),
        Section("B", ""),
    ))
    assert body_of("```\n## A\n``` x\n## B\n").sections() == FrozenList((
        Section("", "```\n## A\n``` x\n## B"),
    ))


def test_a_new_body_replaces_the_whole_body() -> None:
    assert body_given("fresh\ntext").text() == "\nfresh\ntext\n"


def test_a_body_is_its_lines() -> None:
    assert body_of("a\nb").rest == FrozenList(("a", "b"))
    assert Body(FrozenList(("a",))).text() == "a\n"


FOOTER = "prose\n```meta\nkey: 1\n```\n"


def test_a_footer_is_split_from_the_text_before_it() -> None:
    assert footer(FOOTER, "meta") == ("prose\n", "key: 1\n")
    assert footer(FOOTER + "\n  \n", "meta") == ("prose\n", "key: 1\n")
    assert footer("prose\n```meta\r\nk\r\n```\r\n", "meta") == (
        "prose\n",
        "k\r\n",
    )


def test_text_with_no_such_footer_has_none() -> None:
    assert footer("prose\n", "meta") is None
    assert footer(FOOTER, "other") is None
    assert footer("", "meta") is None


def test_a_footer_that_is_wrong_is_refused() -> None:
    assert footer("```meta\nx\n", "meta") == Refused("unclosed meta footer")
    assert footer(FOOTER + FOOTER, "meta") == Refused("duplicate meta footer")
    assert footer(FOOTER + "after\n", "meta") == Refused(
        "the meta footer must be the final block"
    )
