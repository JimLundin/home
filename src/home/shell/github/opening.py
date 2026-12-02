lazy from collections.abc import Sequence

from pydantic import BaseModel, Field

from home.core.github.number import issue_number
from home.core.github.routes import issues_route, verify_record
from home.core.issue.comment import SendUnknown
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.shell.github.client import Response, decoded, sent
from home.shell.github.edits import issue_type
from home.shell.github.issues import ISSUE, Returned, Tracker
lazy from home.core.github.access import AccessError
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue.native import IssueCreate


class Create(BaseModel, frozen=True):
    title: str
    body: str
    labels: Sequence[str]
    issue_type: str | None = Field(serialization_alias="type")


def identified(tracker: Tracker, returned: Returned) -> IssueId | ReadFailure:
    unverified = verify_record(
        tracker.issues.repository,
        tracker.endpoint,
        returned.repository_url,
        returned.url,
        returned.number,
    )
    if unverified is not None:
        return unverified
    number = issue_number(returned.number)
    if number is None:
        return ReadFailure.INVALID_RESPONSE
    return IssueId(str(number))


def _created(tracker: Tracker, reply: Response) -> IssueId | SendFailure:
    returned = decoded(reply, ISSUE)
    if isinstance(returned, AccessError):
        return SendUnknown()
    named = identified(tracker, returned)
    return named if isinstance(named, IssueId) else SendUnknown()


def open_issue(tracker: Tracker, create: IssueCreate) -> IssueId | SendFailure:
    kind = create.issue_type
    resolved = issue_type(tracker, kind) if kind is not None else None
    if resolved is not None and not isinstance(resolved, str):
        return resolved
    body = Create(
        title=create.title,
        body=create.body,
        labels=create.labels,
        issue_type=resolved,
    ).model_dump_json(by_alias=True)
    reply = sent(
        tracker.issues, "POST", issues_route(tracker.issues.repository), body
    )
    return _created(tracker, reply) if isinstance(reply, Response) else reply
