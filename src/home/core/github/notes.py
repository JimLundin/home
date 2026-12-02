lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.github.canvas import canvas_read
from home.core.issue.model import Note
lazy from home.core.issue.comment import Comment


def notes_read(posted: Sequence[Comment]) -> FrozenList[Note]:
    return FrozenList(
        Note(comment.id, comment.author, comment.created, comment.body)
        for comment in posted
        if canvas_read(comment.body.replace("\r\n", "\n")) is None
    )
