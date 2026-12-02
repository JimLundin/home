from typing import Literal
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, TypeAdapter

from home.core.clock import U64_MAX
from home.core.github.access import AccessError, read_failure
from home.core.github.mapping.relate import (
    Adopt,
    AdoptChange,
    Block,
    BlockChange,
    Body,
    Change,
    Orphan,
    OrphanChange,
    Plan,
    Step,
    Unblock,
    UnblockChange,
    plan,
    steps,
)
from home.core.github.native import Here
from home.core.github.routes import (
    address_of,
    blockers_route,
    native_route,
    sub_issue_route,
    sub_issues_route,
)
from home.core.issue.comment import SendRejected
from home.core.issue.relation import RelationChange, Unheld, Unrelatable
from home.core.issue.tracking import ReadFailure
from home.shell.github import issues
from home.shell.github.client import Response, decoded, fetch, sent
lazy from home.core.github.native import Record
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue_ids import IssueId
lazy from home.shell.github.issues import Tracker


class Linked(BaseModel, frozen=True):
    id: int


class SubIssue(BaseModel, frozen=True):
    sub_issue_id: int
    replace_parent: Literal[True] | None = None


class Blocker(BaseModel, frozen=True):
    issue_id: int


class BodyText(BaseModel, frozen=True):
    body: str


LINKED = TypeAdapter(Linked)


def _linked(tracker: Tracker, route: str) -> Linked | ReadFailure:
    reply = fetch(tracker.issues, "GET", route)
    if isinstance(reply, AccessError):
        return read_failure(reply)
    found = decoded(reply, LINKED)
    if isinstance(found, AccessError):
        return ReadFailure.INVALID_RESPONSE
    return found


def _issue(tracker: Tracker, number: int) -> Linked | ReadFailure:
    route = native_route(tracker.issues.repository, Here(number))
    return _linked(tracker, route)


def _identity(tracker: Tracker, blocker: int) -> ReadFailure | tuple[int, int]:
    target = _issue(tracker, blocker)
    return target if isinstance(target, ReadFailure) else (blocker, target.id)


def _checked(
    tracker: Tracker, change: Change
) -> Unrelatable | tuple[int, int] | None:
    match change:
        case AdoptChange() | OrphanChange():
            return None
        case BlockChange(blocker=blocker) | UnblockChange(blocker=blocker):
            return _identity(tracker, blocker)


def _identities(
    tracker: Tracker, planned: Plan
) -> Mapping[int, int] | Unrelatable:
    identities: list[tuple[int, int]] = []
    for change in planned.changes:
        checked = _checked(tracker, change)
        match checked:
            case ReadFailure() | Unheld():
                return checked
            case (blocker, identity):
                identities.append((blocker, identity))
            case None:
                pass
    return FrozenOrderedDict(identities)


def _stepped(
    tracker: Tracker, record: Record, planned: Plan
) -> FrozenList[Step] | Unrelatable:
    child = record.locator.addresses.get("id", "")
    if not (child.isascii() and child.isdecimal() and int(child) <= U64_MAX):
        return ReadFailure.INVALID_RESPONSE
    identities = _identities(tracker, planned)
    if isinstance(identities, ReadFailure | Unheld):
        return identities
    built = steps(planned, int(child), identities)
    return built if built is not None else ReadFailure.INVALID_RESPONSE


def relating(
    tracker: Tracker, issue: IssueId, change: RelationChange
) -> FrozenList[Step] | Unrelatable:
    current = issues.current(tracker, issue)
    if isinstance(current, ReadFailure):
        return current
    record, observed = current
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return address
    if observed.revision is None:
        return ReadFailure.INVALID_RESPONSE
    planned = plan(tracker.reading, record, change)
    if isinstance(planned, Unheld):
        return planned
    return _stepped(tracker, record, planned)


def _call(
    tracker: Tracker, number: int, step: Step
) -> tuple[str, str, str | None]:
    repository = tracker.issues.repository
    match step.request:
        case Adopt(parent=parent, child=child, replace=replace):
            body = SubIssue(
                sub_issue_id=child, replace_parent=True if replace else None
            )
            return (
                "POST",
                sub_issues_route(repository, parent),
                body.model_dump_json(exclude_none=True),
            )
        case Orphan(parent=parent, child=child):
            return (
                "DELETE",
                sub_issue_route(repository, parent),
                SubIssue(sub_issue_id=child).model_dump_json(exclude_none=True),
            )
        case Block(blocker=blocker):
            return (
                "POST",
                blockers_route(repository, number),
                Blocker(issue_id=blocker).model_dump_json(),
            )
        case Unblock(blocker=blocker):
            return (
                "DELETE",
                f"{blockers_route(repository, number)}/{blocker}",
                None,
            )
        case Body(text=text):
            return (
                "PATCH",
                native_route(repository, Here(number)),
                BodyText(body=text).model_dump_json(),
            )


def relate(tracker: Tracker, issue: IssueId, step: Step) -> SendFailure | None:
    address = address_of(issue)
    if isinstance(address, ReadFailure):
        return SendRejected(address)
    method, route, body = _call(tracker, address, step)
    reply = sent(tracker.issues, method, route, body)
    return None if isinstance(reply, Response) else reply
