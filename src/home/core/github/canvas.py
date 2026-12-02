from dataclasses import dataclass
from typing import override
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedSet
from pydantic import TypeAdapter, ValidationError

from home.core.canvas.root import (
    Canvas,
    CanvasError,
    CanvasName,
    Json,
    canvas_encode,
    canvas_markdown,
    canvas_name,
    canvas_parse,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.issue.comment import (
    Comment,
    CommentCreate,
    CommentEdit,
    CommentWrite,
    IssueComment,
)
lazy from home.core.clock import UnixMillis
lazy from home.core.issue_ids import IssueId

LIMIT = 65_536

OPEN = "<!-- conductor-canvas\n"

CLOSE = "\n-->\n"

DATA = "<details>\n<summary>Canvas data</summary>\n\n```json\n"

FENCE = "\n```\n"

NOTICE = "_Conductor keeps this canvas here, and `home canvas put` rewrites this comment on every put, so an edit to it is lost._"

SIGNER = TypeAdapter(str)


@dataclass(frozen=True, slots=True)
class TooLong:
    size: int

    @override
    def __str__(self) -> str:
        return f"its comment would be {self.size} characters, over GitHub's limit of {LIMIT}: split the canvas"


@dataclass(frozen=True, slots=True)
class ReadCanvas:
    name: CanvasName
    by: str
    canvas: Canvas | CanvasError


@dataclass(frozen=True, slots=True)
class ReadStray:
    reason: StrayReason


type Read = ReadCanvas | ReadStray


@dataclass(frozen=True, slots=True)
class Found:
    issue: IssueId
    name: CanvasName
    by: str
    updated: UnixMillis
    canvas: Canvas | CanvasError


def canvas_comment(name: CanvasName, by: str, canvas: Canvas) -> str | TooLong:
    signer = SIGNER.dump_json(by).decode().replace("-", "\\u002d")
    body = f"{OPEN}name: {name}\nby: {signer}\n{CLOSE}{NOTICE}\n\n{canvas_markdown(canvas)}\n{DATA}{canvas_encode(canvas)}{FENCE}\n</details>\n"
    size = len(body)
    return TooLong(size) if size > LIMIT else body


def _normalized(text: str) -> str:
    return text.replace("\r\n", "\n")


def canvas_marked(comments: Sequence[IssueComment]) -> FrozenList[IssueComment]:
    return FrozenList(
        kept for kept in comments if OPEN in _normalized(kept.comment.body)
    )


def _field(marker: str, key: str) -> str | None:
    return next(
        (
            line.removeprefix(f"{key}: ")
            for line in (part.removesuffix("\r") for part in marker.split("\n"))
            if line.startswith(f"{key}: ")
        ),
        None,
    )


def _signer(text: str | None) -> str | None:
    if text is None:
        return None
    try:
        return SIGNER.validate_json(text)
    except ValidationError:
        return None


def _kept_data(rest: str) -> str | None:
    _, found, data = rest.rpartition(DATA)
    if not found:
        return None
    kept, closed, _ = data.partition(FENCE)
    return kept if closed else None


def _canvas_of(signer: str | None, kept: str | None) -> Canvas | CanvasError:
    if signer is None:
        return Json("its marker names no signer")
    if kept is None:
        return Json("it holds no canvas data")
    return canvas_parse(kept)


def canvas_read(text: str) -> Read | None:
    body = _normalized(text)
    _, opened, after_open = body.partition(OPEN)
    if not opened:
        return None
    marker, closed, rest = after_open.partition(CLOSE)
    if not closed:
        return ReadStray(StrayReason.UNREADABLE)
    name_text = _field(marker, "name")
    named = canvas_name(name_text) if name_text is not None else None
    match named:
        case CanvasName():
            pass
        case _:
            return ReadStray(StrayReason.UNNAMED)
    signer = _signer(_field(marker, "by"))
    return ReadCanvas(
        named,
        signer if signer is not None else "",
        _canvas_of(signer, _kept_data(rest)),
    )


def _holds(comment: Comment, name: CanvasName) -> bool:
    match canvas_read(comment.body):
        case ReadCanvas(name=held):
            return held == name
        case _:
            return False


def canvas_write(
    comments: Sequence[Comment], name: CanvasName, body: str
) -> CommentWrite:
    held = next((each for each in comments if _holds(each, name)), None)
    return (
        CommentEdit(held.id, body) if held is not None else CommentCreate(body)
    )


def _found(on: IssueId, comment: Comment, read: ReadCanvas) -> Found:
    return Found(on, read.name, read.by, comment.updated, read.canvas)


def canvas_found(
    comments: Sequence[IssueComment], issue: IssueId | None
) -> Held[Found]:
    canvases: FrozenList[Found] = FrozenList()
    strays: FrozenList[Stray] = FrozenList()
    seen: FrozenOrderedSet[tuple[IssueId, CanvasName]] = FrozenOrderedSet()
    for each in comments:
        if issue is not None and each.issue != issue:
            continue
        comment = each.comment
        match canvas_read(comment.body):
            case None:
                pass
            case ReadStray(reason=reason):
                strays = FrozenList((*strays, Stray(comment.url, reason)))
            case ReadCanvas(name=name) if (each.issue, name) in seen:
                strays = FrozenList((
                    *strays,
                    Stray(comment.url, StrayReason.REPEATED),
                ))
            case ReadCanvas(name=name) as read:
                seen = FrozenOrderedSet((*seen, (each.issue, name)))
                canvases = FrozenList((
                    *canvases,
                    _found(each.issue, comment, read),
                ))
    return Held(
        FrozenList(
            sorted(canvases, key=lambda found: (found.issue, found.name))
        ),
        strays,
    )
