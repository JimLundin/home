from dataclasses import dataclass

lazy from home.core.clock import UnixMillis
lazy from home.core.issue.tracking import ReadFailure
lazy from home.core.issue_ids import IssueId

UNKNOWN = "the outcome of the write is unknown; read the issue and rerun the command if it did not land"


@dataclass(frozen=True, slots=True)
class Comment:
    id: str
    url: str
    body: str
    created: UnixMillis
    updated: UnixMillis
    author: str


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
    message: str = ""


@dataclass(frozen=True, slots=True)
class SendUnknown:
    pass


type SendFailure = SendRejected | SendInvalid | SendUnknown


def send_text(failure: SendFailure) -> str:
    match failure:
        case SendRejected(failure=reason):
            return f"the tracker rejected the write: {reason}"
        case SendInvalid(message=""):
            return "the tracker found the write invalid"
        case SendInvalid(message=message):
            return f"the tracker found the write invalid: {message}"
        case SendUnknown():
            return UNKNOWN
