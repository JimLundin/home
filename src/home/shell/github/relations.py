from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedDict
from pydantic import BaseModel, TypeAdapter

from home.core.github.access import AccessError, read_failure
from home.core.github.mapping.relate import (
    LEVELS,
    Adopt,
    AdoptChange,
    Block,
    BlockChange,
    Body,
    Change,
    Nested,
    Orphan,
    OrphanChange,
    Parent,
    Plan,
    Step,
    Unblock,
    UnblockChange,
    adoptable,
    blockable,
    deeper,
    plan,
    steps,
)
from home.core.github.native import Here, Native
from home.core.github.routes import (
    address_number,
    address_of,
    blockers_route,
    issue_native,
    issue_route,
    native_route,
    sub_issue_route,
    sub_issues_route,
)
from home.core.issue.comment import SendRejected
from home.core.issue.relation import RelationChange, Unheld
from home.core.issue.tracking import ReadFailure
from home.shell.github import issues
from home.shell.github.client import Response, decoded, fetch, sent
lazy from home.core.github.native import Record
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue_ids import IssueId
lazy from home.shell.github.issues import Tracker

type Unrelatable = ReadFailure | Unheld


class SubIssues(BaseModel, frozen=True):
    total: int


class Blocking(BaseModel, frozen=True):
    total_blocking: int


class Linked(BaseModel, frozen=True):
    id: int
    url: str
    parent_issue_url: str | None = None
    sub_issues_summary: SubIssues | None = None
    issue_dependencies_summary: Blocking | None = None


class SubIssue(BaseModel, frozen=True):
    sub_issue_id: int
    replace_parent: Literal[True] | None = None


class Blocker(BaseModel, frozen=True):
    issue_id: int


class BodyText(BaseModel, frozen=True):
    body: str


LINKED = TypeAdapter(Linked)

CHILDREN = TypeAdapter(Sequence[Linked])


@dataclass(frozen=True, slots=True)
class Relating:
    revision: str
    steps: FrozenList[Step]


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


def _ancestors(tracker: Tracker, start: str | None) -> int | ReadFailure:
    ancestors = 0
    above = start
    while above is not None:
        ancestors += 1
        if ancestors > LEVELS:
            break
        route = issue_route(tracker.issues.repository, tracker.endpoint, above)
        if isinstance(route, ReadFailure):
            return route
        found = _linked(tracker, route)
        if isinstance(found, ReadFailure):
            return found
        above = found.parent_issue_url
    return ancestors


def _parent(tracker: Tracker, at: Native) -> Parent | ReadFailure:
    found = _linked(tracker, native_route(tracker.issues.repository, at))
    if isinstance(found, ReadFailure):
        return found
    if found.sub_issues_summary is None:
        return ReadFailure.INVALID_RESPONSE
    ancestors = _ancestors(tracker, found.parent_issue_url)
    if isinstance(ancestors, ReadFailure):
        return ancestors
    return Parent(at, found.sub_issues_summary.total, ancestors)


def _nested(tracker: Tracker, child: Linked) -> Nested | ReadFailure:
    at = issue_native(tracker.issues.repository, tracker.endpoint, child.url)
    if isinstance(at, ReadFailure):
        return at
    summary = child.sub_issues_summary
    return Nested(at, summary.total if summary is not None else None)


def _children(
    tracker: Tracker, parent: Native
) -> FrozenList[Nested] | ReadFailure:
    route = sub_issues_route(tracker.issues.repository, parent)
    reply = fetch(tracker.issues, "GET", route, issues.ONE_HUNDRED)
    if isinstance(reply, AccessError):
        return read_failure(reply)
    found = decoded(reply, CHILDREN)
    if isinstance(found, AccessError) or issues.next_url(reply) is not None:
        return ReadFailure.INVALID_RESPONSE
    nested = [_nested(tracker, child) for child in found]
    failure = next((n for n in nested if isinstance(n, ReadFailure)), None)
    if failure is not None:
        return failure
    return FrozenList(n for n in nested if isinstance(n, Nested))


def _level(
    tracker: Tracker, parents: FrozenList[Native]
) -> FrozenList[Nested] | ReadFailure:
    found: FrozenList[Nested] = FrozenList()
    for parent in parents:
        children = _children(tracker, parent)
        if isinstance(children, ReadFailure):
            return children
        found = FrozenList((*found, *children))
    return found


def _height(tracker: Tracker, number: int) -> int | ReadFailure:
    level: FrozenList[Native] = FrozenList((Here(number),))
    height = 0
    while True:
        nested = _level(tracker, level)
        if isinstance(nested, ReadFailure):
            return nested
        below = deeper(height, nested)
        if below is None:
            return height
        height += 1
        level = below


def _adoptable(
    tracker: Tracker, number: int, parent: Native
) -> Unrelatable | None:
    facts = _parent(tracker, parent)
    if isinstance(facts, ReadFailure):
        return facts
    height = _height(tracker, number)
    if isinstance(height, ReadFailure):
        return height
    return adoptable(facts, height)


def _blockable(tracker: Tracker, blocker: int) -> Unrelatable | tuple[int, int]:
    target = _issue(tracker, blocker)
    if isinstance(target, ReadFailure):
        return target
    if target.issue_dependencies_summary is None:
        return ReadFailure.INVALID_RESPONSE
    unheld = blockable(
        blocker, target.issue_dependencies_summary.total_blocking
    )
    return unheld if unheld is not None else (blocker, target.id)


def _unblockable(
    tracker: Tracker, blocker: int
) -> ReadFailure | tuple[int, int]:
    target = _issue(tracker, blocker)
    return target if isinstance(target, ReadFailure) else (blocker, target.id)


def _checked(
    tracker: Tracker, number: int, change: Change
) -> Unrelatable | tuple[int, int] | None:
    match change:
        case AdoptChange(parent=parent):
            return _adoptable(tracker, number, parent)
        case OrphanChange():
            return None
        case BlockChange(blocker=blocker):
            return _blockable(tracker, blocker)
        case UnblockChange(blocker=blocker):
            return _unblockable(tracker, blocker)


def _identities(
    tracker: Tracker, number: int, planned: Plan
) -> Mapping[int, int] | Unrelatable:
    identities: list[tuple[int, int]] = []
    for change in planned.changes:
        checked = _checked(tracker, number, change)
        match checked:
            case ReadFailure() | Unheld():
                return checked
            case (blocker, identity):
                identities.append((blocker, identity))
            case None:
                pass
    return FrozenOrderedDict(identities)


def _stepped(
    tracker: Tracker, number: int, record: Record, planned: Plan
) -> FrozenList[Step] | Unrelatable:
    child = record.locator.addresses.get("id", "")
    if not child.isdecimal():
        return ReadFailure.INVALID_RESPONSE
    identities = _identities(tracker, number, planned)
    if isinstance(identities, ReadFailure | Unheld):
        return identities
    built = steps(planned, int(child), identities)
    return built if built is not None else ReadFailure.INVALID_RESPONSE


def relating(
    tracker: Tracker, issue: IssueId, change: RelationChange
) -> Relating | Unrelatable:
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
    built = _stepped(tracker, address_number(address), record, planned)
    if isinstance(built, ReadFailure | Unheld):
        return built
    return Relating(observed.revision, built)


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
    method, route, body = _call(tracker, address_number(address), step)
    reply = sent(tracker.issues, method, route, body)
    return None if isinstance(reply, Response) else reply
