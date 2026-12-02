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
from home.core.github.notes import notes_read
from home.core.issue.comment import Comment
from home.core.issue.model import Note


def posted(identity: str, body: str) -> Comment:
    return Comment(
        identity, "", body, UnixMillis(5000), UnixMillis(5000), "reader"
    )


def note(identity: str, text: str) -> Note:
    return Note(identity, "reader", UnixMillis(5000), text)


def test_a_comment_is_a_note_and_a_canvas_is_not() -> None:
    said = "status open→done: landed"
    named = canvas_name("design")
    assert isinstance(named, CanvasName)
    drawn = canvas_new("Why", (ProseBlock(prose=ProseText(text="Because.")),))
    assert isinstance(drawn, Canvas)
    held = canvas_comment(named, "devbox·claude", drawn)
    assert isinstance(held, str)
    assert notes_read((posted("1", said), posted("2", held))) == FrozenList((
        note("1", said),
    ))
