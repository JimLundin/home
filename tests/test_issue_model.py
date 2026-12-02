from dataclasses import replace

import pytest
from ordered import FrozenList, FrozenOrderedDict

from home.core.ids import ProjectId
from home.core.issue.model import (
    Bool,
    Entry,
    Issue,
    NoteEvent,
    Stage,
    Status,
    Text,
    Texts,
    datum_text,
    entry_of,
    issue_text,
    issue_texts,
    moved_by_tracker,
)
from home.core.issue_ids import IssueId

AT = "2026-11-22T17:26:37Z"

BY = "laptop·claude"


def entry(event: NoteEvent | Stage | Status, text: str) -> Entry:
    return Entry(AT, BY, event, text)


def issue(status: str, log: FrozenList[Entry]) -> Issue:
    return Issue(
        IssueId("a"),
        ProjectId("a1fa00"),
        None,
        "title",
        "task",
        status,
        None,
        FrozenOrderedDict({
            "priority": Text("high"),
            "areas": Texts(FrozenList(("app",))),
            "flag": Bool(flag=True),
        }),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        log,
        FrozenList(),
        "main",
        FrozenList(),
    )


def test_a_log_line_reads_back_as_the_entry_that_wrote_it() -> None:
    entries = (
        entry(NoteEvent(), "opened."),
        entry(Status("open", "done"), "landed: and merged"),
        entry(Stage("none", "build"), ""),
    )
    for written in entries:
        assert entry_of(str(written)) == written


def test_a_line_that_names_no_time_and_no_one_is_a_note_as_written() -> None:
    for line in ("just words", "someone note: no time", "a b c d: e"):
        assert entry_of(line) == Entry(None, None, NoteEvent(), line)


def test_a_log_line_is_written_with_its_time_author_and_event() -> None:
    assert (
        str(entry(Status("open", "done"), "ok"))
        == f"{AT} {BY} status open→done: ok"
    )
    assert str(entry(Stage("a", "b"), "ok")) == f"{AT} {BY} stage a→b: ok"
    assert str(entry(NoteEvent(), "ok")) == f"{AT} {BY} note: ok"


def test_an_entry_without_time_or_author_is_written_as_its_text() -> None:
    assert str(Entry(AT, None, NoteEvent(), "bare")) == "bare"
    assert str(Entry(None, BY, NoteEvent(), "bare")) == "bare"


@pytest.mark.parametrize(
    "line",
    [
        f"{AT} {BY} note extra: text",
        f"{AT} {BY} stage a→b extra: text",
        f"{AT} {BY} stage ab: text",
        f"{AT} {BY} status ab: text",
        f"{AT} {BY} stage: text",
        f"{AT} {BY} unknown: text",
        f"{AT} {BY}: text",
        f"{AT}: text",
        f"2026-11-22 {BY} note: text",
    ],
)
def test_a_malformed_structured_line_is_a_note_as_written(line: str) -> None:
    assert entry_of(line) == Entry(None, None, NoteEvent(), line)


def test_a_datum_gives_text_only_when_it_is_text() -> None:
    assert datum_text(Text("high")) == "high"
    assert datum_text(Texts(FrozenList(("a",)))) is None
    assert datum_text(Bool(flag=False)) is None


def test_an_issue_reads_its_text_and_texts_fields() -> None:
    held = issue("open", FrozenList())
    assert issue_text(held, "priority") == "high"
    assert issue_text(held, "flag") is None
    assert issue_text(held, "missing") is None
    assert issue_texts(held, "areas") == FrozenList(("app",))
    assert issue_texts(held, "priority") == FrozenList()
    assert issue_texts(held, "missing") == FrozenList()


def test_a_status_moved_by_the_tracker_is_undone() -> None:
    moved = Entry(AT, "github", Status("open", "done"), "closed")
    held = issue("done", FrozenList((moved,)))
    assert moved_by_tracker(held) == replace(held, status="open")


def test_a_move_signed_by_home_or_unrelated_is_not_undone() -> None:
    signed = entry(Status("open", "done"), "closed")
    assert moved_by_tracker(issue("done", FrozenList((signed,)))) is None
    other = Entry(AT, "github", Status("open", "done"), "closed")
    assert moved_by_tracker(issue("open", FrozenList((other,)))) is None
    stage = Entry(AT, "github", Stage("a", "b"), "")
    assert moved_by_tracker(issue("done", FrozenList((stage,)))) is None
    unsigned = Entry(None, None, Status("open", "done"), "closed")
    assert moved_by_tracker(issue("done", FrozenList((unsigned,)))) is None
    assert moved_by_tracker(issue("done", FrozenList())) is None
