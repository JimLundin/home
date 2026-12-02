from ordered import FrozenList

from home.core.canvas.root import (
    Canvas,
    CanvasName,
    ProseBlock,
    ProseText,
    canvas_name,
    canvas_new,
)
from home.core.clock import UnixMillis
from home.core.github.canvas import canvas_comment
from home.core.github.log import Log, log_comment, log_read
from home.core.issue.comment import Comment
from home.core.issue.model import Entry, Note, Stage


def posted(identity: str, body: str) -> Comment:
    return Comment(
        identity, "", body, UnixMillis(5000), UnixMillis(5000), "reader"
    )


def moved() -> Entry:
    return Entry(
        "2026-11-28T10:00:00Z",
        "devbox·claude",
        Stage("spec", "slice"),
        "signed off\nby the owner",
    )


def note(identity: str, text: str) -> Note:
    return Note(identity, "reader", UnixMillis(5000), text)


def test_a_log_comment_reads_back_as_the_entry_it_was_written_from() -> None:
    body = log_comment(moved())
    assert body == (
        "<!-- conductor-log\n\n-->\n2026-11-28T10:00:00Z devbox·claude stage spec→slice: signed off\nby the owner\n"
    )
    assert log_read((posted("1", body.replace("\n", "\r\n")),)) == Log(
        FrozenList((moved(),)), FrozenList()
    )


def test_a_log_comment_written_with_an_operation_marker_still_reads() -> None:
    body = "<!-- conductor-log\nconductor-operation 0707/11\n-->\n2026-11-28T10:00:00Z devbox·claude stage spec→slice: signed off\nby the owner\n"
    assert log_read((posted("1", body),)) == Log(
        FrozenList((moved(),)), FrozenList()
    )


def test_a_person_s_comment_is_a_note_even_when_it_reads_like_a_move_and_a_canvas_is_neither() -> (
    None
):
    said = "2026-11-28T10:00:00Z owner stage spec→slice: signed off"
    named = canvas_name("design")
    assert isinstance(named, CanvasName)
    drawn = canvas_new("Why", (ProseBlock(prose=ProseText(text="Because.")),))
    assert isinstance(drawn, Canvas)
    held = canvas_comment(named, "devbox·claude", drawn)
    assert isinstance(held, str)
    quoted = f"> {log_comment(moved())}"
    assert log_read((
        posted("1", said),
        posted("2", held),
        posted("3", quoted),
    )) == Log(FrozenList(), FrozenList((note("1", said), note("3", quoted))))


def test_a_marker_that_never_closes_is_a_note() -> None:
    body = "<!-- conductor-log\nno close"
    assert log_read((posted("1", body),)) == Log(
        FrozenList(), FrozenList((note("1", body),))
    )
