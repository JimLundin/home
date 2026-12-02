from dataclasses import dataclass

lazy from home.core.clock import UnixMillis
lazy from home.core.issue.tracking import ReadFailure
lazy from home.core.issue_ids import IssueId


@dataclass(frozen=True, slots=True)
class Comment:
    id: str
    url: str
    body: str
    created: UnixMillis
    updated: UnixMillis


@dataclass(frozen=True, slots=True)
class IssueComment:
    issue: IssueId
    comment: Comment


@dataclass(frozen=True, slots=True)
class CommentCreate:
    body: str


@dataclass(frozen=True, slots=True)
class CommentEdit:
    comment: str
    body: str


type CommentWrite = CommentCreate | CommentEdit


@dataclass(frozen=True, slots=True)
class SendRejected:
    failure: ReadFailure


@dataclass(frozen=True, slots=True)
class SendInvalid:
    pass


@dataclass(frozen=True, slots=True)
class SendUnknown:
    pass


type SendFailure = SendRejected | SendInvalid | SendUnknown


def comment_body(write: CommentWrite) -> str:
    match write:
        case CommentCreate(body=body) | CommentEdit(body=body):
            return body
