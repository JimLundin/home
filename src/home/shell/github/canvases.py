from typing import TYPE_CHECKING

from ordered import FrozenList, FrozenOrderedSet

from home.core.github.canvas import (
    Found,
    TooLong,
    canvas_comment,
    canvas_found,
    canvas_write,
)
from home.core.issue.comment import (
    Comment,
    IssueComment,
    SendFailure,
    SendInvalid,
    SendRejected,
    SendUnknown,
)
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.shell.github import comments
lazy from home.core.canvas.stray import Held
lazy from home.core.issue_ids import IssueId
lazy from home.shell.github.client import Client

if TYPE_CHECKING:
    from home.core.canvas.root import CanvasFile, CanvasKey

UNKNOWN_OUTCOME = "the outcome of the write is unknown; read the issue and rerun the command if it did not land"


def _unavailable(error: object) -> Refused:
    return Refused(f"GitHub's canvases: {error}")


def _send_text(failure: SendFailure) -> str:
    match failure:
        case SendRejected(failure=rejected):
            return f"the tracker rejected the write: {rejected}"
        case SendInvalid():
            return "the tracker found the write invalid"
        case SendUnknown():
            return UNKNOWN_OUTCOME


def _refused(key: CanvasKey, reason: object) -> Refused:
    return Refused(f"canvas {key.name} of {key.project}/{key.issue}: {reason}")


def found(client: Client, issue: IssueId) -> Held[Found] | Refused:
    listed = comments.issue_comments(client, issue)
    if isinstance(listed, ReadFailure):
        return _unavailable(listed)
    return canvas_found(
        FrozenList(IssueComment(issue, comment) for comment in listed), issue
    )


def every(
    client: Client, listed: FrozenOrderedSet[IssueId]
) -> Held[Found] | Refused:
    marked = comments.marked_comments(client)
    if isinstance(marked, ReadFailure):
        return _unavailable(marked)
    return canvas_found(
        FrozenList(each for each in marked if each.issue in listed), None
    )


def put(client: Client, key: CanvasKey, file: CanvasFile) -> Refused | None:
    body = canvas_comment(key.name, file.by, file.canvas)
    if isinstance(body, TooLong):
        return _refused(key, body)
    existing = comments.issue_comments(client, key.issue)
    if isinstance(existing, ReadFailure):
        return _unavailable(existing)
    sent = comments.send(
        client, key.issue, canvas_write(existing, key.name, body)
    )
    return None if isinstance(sent, Comment) else _unavailable(_send_text(sent))
