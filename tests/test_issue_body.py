from ordered import FrozenList

from home.core.issue.body import (
    Body,
    body_new,
    body_of,
    checklist_line,
    footer,
    log_line,
)
from home.core.issue.model import (
    ChecklistItem,
    Entry,
    NoteEvent,
    Section,
    Status,
)
from home.core.refusal import Refused

AT = "2026-11-22T17:26:37Z"

BY = "laptop·claude"

FIRST = Entry(AT, BY, NoteEvent(), "opened.")

DOCUMENT = f"""
## Why

Because.

## Checklist
- [ ] one
- [x] two
- [X] three

## Notes
- {AT} {BY} note: opened.
  and more
- {AT} {BY} status open→done: shipped
"""

ONE = ChecklistItem(done=False, text="one")


def test_a_new_body_lists_its_sections_and_the_first_note() -> None:
    body = body_new(FrozenList(("Why", "How")), FIRST)
    assert body.text() == (
        f"\n## Why\n\n## How\n\n## Notes\n\n- {AT} {BY} note: opened.\n"
    )
    assert body.sections() == FrozenList((
        Section("Why", ""),
        Section("How", ""),
    ))
    assert body.log() == FrozenList((FIRST,))


def test_text_is_read_back_as_the_lines_that_made_it() -> None:
    assert body_of(DOCUMENT).text() == DOCUMENT
    assert not body_of("").text()
    assert body_of("a\r\nb\r").text() == "a\nb\r\n"


def test_sections_are_read_by_heading() -> None:
    assert body_of(DOCUMENT).sections() == FrozenList((
        Section("Why", "Because."),
    ))
    assert body_of("intro\n\n## Why\nx\n## Empty\n").sections() == FrozenList((
        Section("", "intro"),
        Section("Why", "x"),
        Section("Empty", ""),
    ))
    assert body_of("\n\n").sections() == FrozenList()


def test_the_body_text_stops_at_the_checklist_or_notes() -> None:
    assert (
        body_of("intro\n\n## Why\nx\n## Notes\n- y\n").body_text()
        == "intro\n\n## Why\nx"
    )
    assert body_of("just this\n").body_text() == "just this"


def test_the_checklist_is_read_from_its_section_only() -> None:
    items = body_of(DOCUMENT + "- [ ] stray\n").checklist()
    assert items == FrozenList((
        ONE,
        ChecklistItem(done=True, text="two"),
        ChecklistItem(done=True, text="three"),
    ))
    odd = body_of("## Checklist\nnot an item\n- [-] odd\n")
    assert odd.checklist() == FrozenList()


def test_the_log_joins_continuation_lines() -> None:
    log = body_of(DOCUMENT).log()
    assert [entry.text for entry in log] == ["opened.\nand more", "shipped"]
    assert [entry.event for entry in log] == [
        NoteEvent(),
        Status("open", "done"),
    ]


def test_a_continuation_with_no_entry_is_ignored() -> None:
    assert body_of("## Notes\n  orphan\n").log() == FrozenList()


def test_code_fences_hide_headings_and_items() -> None:
    fenced = (
        "intro\n```\n## Notes\n- [ ] no\n```\n## Checklist\n```\n- [ ] no\n```\n"
        "- [ ] yes\n~~~\n## Notes\n~~~\n"
    )
    body = body_of(fenced)
    assert body.checklist() == FrozenList((
        ChecklistItem(done=False, text="yes"),
    ))
    assert body.log() == FrozenList()
    assert body.body_text() == "intro\n```\n## Notes\n- [ ] no\n```"


def test_a_longer_fence_is_closed_only_by_an_equal_or_longer_one() -> None:
    body = body_of("````\n```\n## Notes\n````\n## Checklist\n- [ ] a\n")
    assert body.checklist() == FrozenList((
        ChecklistItem(done=False, text="a"),
    ))
    assert body_of("```\n## Checklist\n``` x\n- [ ] a\n").checklist() == (
        FrozenList()
    )
    assert body_of("``` a`b\n## Checklist\n- [ ] a\n").checklist() == (
        FrozenList((ChecklistItem(done=False, text="a"),))
    )
    assert body_of("    ```\n## Checklist\n- [ ] a\n").checklist() == (
        FrozenList((ChecklistItem(done=False, text="a"),))
    )


def test_a_new_body_replaces_only_the_body() -> None:
    replaced = body_of("old\n\n## Checklist\n- [ ] one\n").body("fresh\ntext")
    assert replaced.text() == "\nfresh\ntext\n\n## Checklist\n- [ ] one\n"
    assert body_of("old").body("new").text() == "\nnew\n"


def test_an_item_is_added_to_the_checklist() -> None:
    added = body_of(DOCUMENT).add_item("four")
    assert [item.text for item in added.checklist()] == [
        "one",
        "two",
        "three",
        "four",
    ]
    assert added.log() == body_of(DOCUMENT).log()


def test_an_item_creates_the_checklist_before_the_notes() -> None:
    added = body_of("intro\n\n## Notes\n- x\n").add_item("one")
    assert added.text() == "intro\n\n## Checklist\n- [ ] one\n\n## Notes\n- x\n"


def test_an_item_creates_the_checklist_at_the_end_without_notes() -> None:
    assert (
        body_of("intro\n").add_item("one").text()
        == "intro\n\n## Checklist\n- [ ] one\n"
    )
    assert body_of("").add_item("one").text() == "## Checklist\n- [ ] one\n"


def test_an_item_is_checked_and_unchecked() -> None:
    checked = body_of(DOCUMENT).check(0, done=True)
    assert checked is not None
    assert [item.done for item in checked.checklist()] == [True, True, True]
    unchecked = checked.check(2, done=False)
    assert unchecked is not None
    assert unchecked.checklist() == FrozenList((
        ChecklistItem(done=True, text="one"),
        ChecklistItem(done=True, text="two"),
        ChecklistItem(done=False, text="three"),
    ))


def test_an_item_that_is_not_there_is_neither_checked_nor_removed() -> None:
    body = body_of(DOCUMENT)
    assert body.check(3, done=True) is None
    assert body.check(-1, done=True) is None
    assert body.remove_item(3) is None
    assert body.remove_item(-1) is None


def test_an_item_is_removed() -> None:
    removed = body_of(DOCUMENT).remove_item(1)
    assert removed is not None
    assert [item.text for item in removed.checklist()] == ["one", "three"]


def test_a_log_entry_is_appended_to_the_notes() -> None:
    entry = Entry(AT, BY, NoteEvent(), "first\nsecond")
    logged = body_of(DOCUMENT).log_entry(entry)
    assert [*logged.log()][2:] == [entry]
    assert len(logged.log()) == 3


def test_a_log_entry_creates_the_notes_at_the_end() -> None:
    logged = body_of("intro\n").log_entry(FIRST)
    assert logged.text() == f"intro\n\n## Notes\n- {AT} {BY} note: opened.\n"
    assert body_of("").log_entry(FIRST).log() == FrozenList((FIRST,))


def test_a_checklist_line_marks_done_items() -> None:
    assert checklist_line(ChecklistItem(done=True, text="a")) == "- [x] a"
    assert checklist_line(ONE) == "- [ ] one"


def test_a_log_line_indents_every_line_after_the_first() -> None:
    entry = Entry(AT, BY, NoteEvent(), "a\nb")
    assert log_line(entry) == f"- {AT} {BY} note: a\n  b"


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
