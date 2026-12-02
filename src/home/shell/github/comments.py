from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from ordered import FrozenList
from pydantic import AwareDatetime, BaseModel, TypeAdapter

from home.core.clock import ONE_MILLISECOND, UnixMillis
from home.core.github.access import AccessError
from home.core.github.canvas import canvas_marked
from home.core.github.log import Posted
from home.core.github.native import u64_read
from home.core.github.number import issue_number_read
from home.core.github.routes import address_number, address_of, issues_route
from home.core.issue.comment import (
    Comment,
    CommentCreate,
    CommentEdit,
    CommentWrite,
    IssueComment,
    SendFailure,
    SendRejected,
    SendUnknown,
)
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github.client import (
    NO_PARAMETERS,
    Client,
    Response,
    decoded,
    pages,
    sent,
)

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Author(BaseModel, frozen=True):
    login: str


class Wire(BaseModel, frozen=True):
    id: int
    html_url: str
    created_at: AwareDatetime
    updated_at: AwareDatetime | None = None
    body: str | None = None
    issue_url: str | None = None
    user: Author


class Edit(BaseModel, frozen=True):
    body: str


@dataclass(frozen=True, slots=True)
class Request:
    method: str
    route: str
    body: str


COMMENTS = TypeAdapter(Sequence[Wire])

COMMENT = TypeAdapter(Wire)


def millis_of(at: AwareDatetime) -> UnixMillis | ReadFailure:
    elapsed = (at - EPOCH) // ONE_MILLISECOND
    if elapsed < 0:
        return ReadFailure.INVALID_RESPONSE
    return UnixMillis(elapsed)


def collected[T](
    results: Iterable[T | ReadFailure],
) -> FrozenList[T] | ReadFailure:
    found: FrozenList[T] = FrozenList()
    for result in results:
        if isinstance(result, ReadFailure):
            return result
        found = FrozenList((*found, result))
    return found


def _comment(wire: Wire) -> Comment | ReadFailure:
    created = millis_of(wire.created_at)
    updated = millis_of(
        wire.updated_at if wire.updated_at is not None else wire.created_at
    )
    match (created, updated):
        case (UnixMillis(), UnixMillis()):
            return Comment(
                str(wire.id),
                wire.html_url,
                wire.body if wire.body is not None else "",
                created,
                updated,
            )
        case (ReadFailure() as failure, _) | (_, ReadFailure() as failure):
            return failure


def _posted(wire: Wire) -> Posted | ReadFailure:
    created = millis_of(wire.created_at)
    if isinstance(created, ReadFailure):
        return created
    return Posted(
        str(wire.id),
        wire.user.login,
        created,
        wire.body if wire.body is not None else "",
    )


def _commented(wire: Wire) -> IssueId | ReadFailure:
    _, _, segment = (
        wire.issue_url if wire.issue_url is not None else ""
    ).rpartition("/")
    number = issue_number_read(segment)
    return (
        IssueId(str(number))
        if number is not None
        else ReadFailure.INVALID_RESPONSE
    )


def _issue_comment(wire: Wire) -> IssueComment | ReadFailure:
    issue = _commented(wire)
    comment = _comment(wire)
    match (issue, comment):
        case (IssueId(), Comment()):
            return IssueComment(issue, comment)
        case (ReadFailure() as failure, _) | (_, ReadFailure() as failure):
            return failure


def _listed(client: Client, issue: IssueId) -> Sequence[Wire] | ReadFailure:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return address
    route = (
        f"{issues_route(client.repository)}/{address_number(address)}/comments"
    )
    return pages(client, route, NO_PARAMETERS, COMMENTS)


def issue_comments(
    client: Client, issue: IssueId
) -> FrozenList[Comment] | ReadFailure:
    listed = _listed(client, issue)
    if isinstance(listed, ReadFailure):
        return listed
    return collected(_comment(wire) for wire in listed)


def posted(client: Client, issue: IssueId) -> FrozenList[Posted] | ReadFailure:
    listed = _listed(client, issue)
    if isinstance(listed, ReadFailure):
        return listed
    return collected(_posted(wire) for wire in listed)


def marked_comments(client: Client) -> FrozenList[IssueComment] | ReadFailure:
    route = f"{issues_route(client.repository)}/comments"
    listed = pages(client, route, NO_PARAMETERS, COMMENTS)
    if isinstance(listed, ReadFailure):
        return listed
    items = collected(_issue_comment(wire) for wire in listed)
    return canvas_marked(items) if not isinstance(items, ReadFailure) else items


def _request(
    client: Client, number: int, write: CommentWrite
) -> Request | SendFailure:
    issues = issues_route(client.repository)
    match write:
        case CommentCreate(body=body):
            return Request("POST", f"{issues}/{number}/comments", body)
        case CommentEdit(comment=comment, body=body):
            identifier = u64_read(comment)
            return (
                Request("PATCH", f"{issues}/comments/{identifier}", body)
                if identifier is not None
                else SendRejected(ReadFailure.INVALID_CONFIGURATION)
            )


def _made(reply: Response) -> Comment | SendFailure:
    wire = decoded(reply, COMMENT)
    if isinstance(wire, AccessError):
        return SendUnknown()
    made = _comment(wire)
    return made if isinstance(made, Comment) else SendUnknown()


def _sent(client: Client, request: Request) -> Comment | SendFailure:
    body = Edit(body=request.body).model_dump_json()
    reply = sent(client, request.method, request.route, body)
    return _made(reply) if isinstance(reply, Response) else reply


def send(
    client: Client, issue: IssueId, write: CommentWrite
) -> Comment | SendFailure:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return SendRejected(address)
    match _request(client, address_number(address), write):
        case Request() as request:
            return _sent(client, request)
        case failure:
            return failure
