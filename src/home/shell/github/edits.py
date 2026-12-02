from dataclasses import dataclass
lazy from collections.abc import Sequence

from pydantic import BaseModel, Field

from home.core.github.access import AccessError, read_failure
from home.core.github.board import issue_type as named_issue_type
from home.core.github.routes import (
    Address,
    address_number,
    address_of,
    address_returned,
    address_route,
    verify_record,
)
from home.core.issue.comment import SendInvalid, SendRejected
from home.core.issue.native import (
    AddLabel,
    Board,
    Close,
    IssueType,
    IssueWrite,
    Milestone,
    NativeIssue,
    RemoveLabel,
    Reopen,
)
from home.core.issue.native import Body as BodyWrite
from home.core.issue.native import Title as TitleWrite
from home.core.issue.tracking import ReadFailure
from home.shell.github import issues
from home.shell.github.board import issue_types, set_field
from home.shell.github.client import Response, sent
from home.shell.github.issues import Returned, Tracker
from home.shell.github.milestones import set_milestone
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue_ids import IssueId

ALPHANUMERIC = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


class Labels(BaseModel, frozen=True):
    labels: Sequence[str]


class Patch(BaseModel, frozen=True):
    title: str | None = None
    body: str | None = None
    state: str | None = None
    state_reason: str | None = None
    issue_type: str | None = Field(default=None, serialization_alias="type")

    def encoded(self) -> str:
        return self.model_dump_json(exclude_none=True, by_alias=True)


@dataclass(frozen=True, slots=True)
class Call:
    method: str
    route: str
    body: str | None


def _identified(
    tracker: Tracker, address: Address, returned: Returned
) -> NativeIssue | ReadFailure:
    mismatch = address_returned(
        address, returned.number, pull_request=returned.pull_request is not None
    )
    if mismatch is not None:
        return mismatch
    unverified = verify_record(
        tracker.issues.repository,
        tracker.endpoint,
        returned.repository_url,
        returned.url,
        returned.number,
    )
    if unverified is not None:
        return unverified
    held = issues.held_by(tracker, returned.node_id)
    if isinstance(held, ReadFailure):
        return held
    return issues.native(returned, held.values)


def native_issue(tracker: Tracker, issue: IssueId) -> NativeIssue | ReadFailure:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return address
    match issues.fetch_issue(tracker, address):
        case issues.Redirect():
            return ReadFailure.IDENTITY_CONFLICT
        case issues.Missing():
            return ReadFailure.DELETED
        case ReadFailure() as failure:
            return failure
        case Returned() as returned:
            return _identified(tracker, address, returned)


def issue_type(tracker: Tracker, kind: str) -> str | SendFailure:
    types = issue_types(tracker.issues)
    if isinstance(types, AccessError):
        return SendRejected(read_failure(types))
    named = named_issue_type(kind, types)
    return named if named is not None else SendInvalid()


def _percent_encoded(name: str) -> str:
    return "".join(
        character
        if character in ALPHANUMERIC
        else "".join(f"%{byte:02X}" for byte in character.encode())
        for character in name
    )


def _patch(write: IssueWrite) -> Patch | None:
    match write:
        case TitleWrite(to=to):
            return Patch(title=to)
        case BodyWrite(to=to):
            return Patch(body=to)
        case Close(reason=reason):
            return Patch(state="closed", state_reason=reason)
        case Reopen():
            return Patch(state="open")
        case _:
            return None


def _typed(tracker: Tracker, route: str, kind: str) -> Call | SendFailure:
    resolved = issue_type(tracker, kind)
    if isinstance(resolved, str):
        return Call("PATCH", route, Patch(issue_type=resolved).encoded())
    return resolved


def _call(
    tracker: Tracker, route: str, write: IssueWrite
) -> Call | SendFailure:
    match write:
        case AddLabel(name=name):
            body = Labels(labels=[name]).model_dump_json()
            return Call("POST", f"{route}/labels", body)
        case RemoveLabel(name=name):
            return Call(
                "DELETE", f"{route}/labels/{_percent_encoded(name)}", None
            )
        case IssueType(to=to):
            return _typed(tracker, route, to)
        case _:
            patch = _patch(write)
            if patch is None:
                return SendRejected(ReadFailure.INVALID_CONFIGURATION)
            return Call("PATCH", route, patch.encoded())


def _patched(
    tracker: Tracker, address: Address, write: IssueWrite
) -> SendFailure | None:
    route = address_route(address, tracker.issues.repository)
    match _call(tracker, route, write):
        case Call(method=method, route=target, body=body):
            reply = sent(tracker.issues, method, target, body)
            return None if isinstance(reply, Response) else reply
        case failure:
            return failure


def apply(
    tracker: Tracker, issue: IssueId, write: IssueWrite
) -> SendFailure | None:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return SendRejected(address)
    match write:
        case Board(name=name, to=to):
            return set_field(tracker.items(), address_number(address), name, to)
        case Milestone(to=to):
            return set_milestone(tracker.issues, address_number(address), to)
        case _:
            return _patched(tracker, address, write)
