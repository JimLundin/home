from dataclasses import dataclass
lazy from collections.abc import Iterable

lazy from ordered import FrozenList

from home.core.flow.change import Change, MutationNote, MutationRelate
from home.core.github.log import log_comment
from home.core.github.mapping.milestone import following
from home.core.github.mapping.writes import opening, settling, writes
from home.core.issue.comment import (
    Comment,
    CommentCreate,
    SendInvalid,
    SendRejected,
    SendUnknown,
)
from home.core.issue.native import revision
from home.core.issue.relation import RelationChange, Unheld, Unrelatable
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId
from home.core.milestone.membership import followers
from home.core.refusal import Refused
from home.shell.github import comments, edits, issues, relations
from home.shell.github import opening as opened
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.github.mapping.relate import Step
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue.model import Entry
lazy from home.core.issue.native import IssueWrite
lazy from home.shell.github.issues import Tracker

MOST_RELATION_STEPS = 16

UNKNOWN = "the outcome of the write is unknown; read the issue and rerun the command if it did not land"


@dataclass(frozen=True, slots=True)
class Unfinished:
    opened: IssueId
    refused: Refused


def _unread(failure: ReadFailure) -> Refused:
    return Refused(f"could not read the issue's comments: {failure}")


def _unable(refused: Refused) -> Refused:
    return Refused(f"the tracker can't make the change: {refused.reason}")


def _failed(failure: SendFailure, applied: int | None = None) -> Refused:
    match failure:
        case SendRejected(failure=reason) if applied is not None:
            return Refused(
                f"the tracker rejected the write after {applied} of its writes: {reason}"
            )
        case SendRejected(failure=reason):
            return Refused(f"the tracker rejected the write: {reason}")
        case SendInvalid():
            return Refused("the tracker found the write invalid")
        case SendUnknown():
            return Refused(UNKNOWN)


def _applied(
    tracker: Tracker, issue: IssueId, planned: FrozenList[IssueWrite]
) -> Refused | None:
    for done, write in enumerate(planned):
        failure = edits.apply(tracker, issue, write)
        if failure is not None:
            return _failed(failure, done)
    return None


def _first_refusal(results: Iterable[Refused | None]) -> Refused | None:
    return next((result for result in results if result is not None), None)


def _unrelatable(planned: Unrelatable) -> Refused:
    match planned:
        case ReadFailure():
            return _unread(planned)
        case Unheld(reason=reason):
            return Refused(reason)


def _stalled(
    planned: FrozenList[Step] | Unrelatable, sent: str | None
) -> Refused | None:
    match planned:
        case ReadFailure() | Unheld():
            return (
                Refused(UNKNOWN) if sent is not None else _unrelatable(planned)
            )
        case _ if any(step.effect == sent for step in planned):
            return Refused(UNKNOWN)
        case _:
            return None


def _related(
    tracker: Tracker, issue: IssueId, relation: RelationChange
) -> Refused | None:
    sent: str | None = None
    for _ in range(MOST_RELATION_STEPS):
        planned = relations.relating(tracker, issue, relation)
        stalled = _stalled(planned, sent)
        if stalled is not None:
            return stalled
        if not planned or isinstance(planned, ReadFailure | Unheld):
            return None
        step = next(iter(planned))
        failure = relations.relate(tracker, issue, step)
        if failure is not None:
            return _failed(failure)
        sent = step.effect
    return Refused(UNKNOWN)


def _relations(
    tracker: Tracker, issue: IssueId, change: Change
) -> Refused | None:
    return _first_refusal(
        _related(
            tracker, issue, RelationChange(mutation.relation, mutation.targets)
        )
        for mutation in change.mutations
        if isinstance(mutation, MutationRelate)
    )


def _posted(tracker: Tracker, issue: IssueId, entry: Entry) -> Refused | None:
    sent = comments.send(
        tracker.issues, issue, CommentCreate(log_comment(entry))
    )
    return None if isinstance(sent, Comment) else _failed(sent)


def _noted(tracker: Tracker, issue: IssueId, change: Change) -> Refused | None:
    return _first_refusal(
        _posted(tracker, issue, mutation.entry)
        for mutation in change.mutations
        if isinstance(mutation, MutationNote)
    )


def _settled(
    tracker: Tracker, issue: IssueId, planned: FrozenList[IssueWrite]
) -> Refused | None:
    if not planned:
        return None
    native = edits.native_issue(tracker, issue)
    if isinstance(native, ReadFailure):
        return _unread(native)
    return _applied(tracker, issue, planned)


def _finished(
    tracker: Tracker,
    made: IssueId,
    change: Change,
    settled: FrozenList[IssueWrite],
) -> IssueId | Unfinished:
    settling_refused = _settled(tracker, made, settled)
    refused = (
        settling_refused
        if settling_refused is not None
        else _relations(tracker, made, change)
    )
    return Unfinished(made, refused) if refused is not None else made


def _opened(tracker: Tracker, change: Change) -> IssueId | Refused | Unfinished:
    reading = tracker.reading
    create = opening(reading.flow, reading.config, change)
    if isinstance(create, Refused):
        return _unable(create)
    settled = settling(reading.flow, reading.config, change)
    if isinstance(settled, Refused):
        return _unable(settled)
    match opened.open_issue(tracker, create):
        case IssueId() as made:
            return _finished(tracker, made, change, settled)
        case failure:
            return _failed(failure)


def _logged(tracker: Tracker, issue: IssueId) -> Refused | None:
    moved = issues.unlogged(tracker, issue)
    if isinstance(moved, ReadFailure):
        return _unread(moved)
    return _posted(tracker, issue, moved) if moved is not None else None


def _current(
    tracker: Tracker, change: Change
) -> FrozenList[IssueWrite] | Refused:
    seen = change.observation.revision
    if seen is None:
        return _unable(
            Refused("the issue was read without a revision to compare")
        )
    native = edits.native_issue(tracker, change.observation.id())
    if isinstance(native, ReadFailure):
        return _unread(native)
    if revision(native) != seen:
        return Refused("the observed preconditions have changed")
    reading = tracker.reading
    planned = writes(reading.flow, reading.config, native, change.mutations)
    return _unable(planned) if isinstance(planned, Refused) else planned


def _edited(tracker: Tracker, change: Change) -> IssueId | Refused:
    issue = change.observation.id()
    refused = _logged(tracker, issue)
    if refused is not None:
        return refused
    planned = _current(tracker, change)
    if isinstance(planned, Refused):
        return planned
    applied = _applied(tracker, issue, planned)
    refused = (
        applied if applied is not None else _relations(tracker, issue, change)
    )
    return refused if refused is not None else issue


def _followed(
    tracker: Tracker, issue: IssueId, title: str | None
) -> Refused | None:
    native = edits.native_issue(tracker, issue)
    if isinstance(native, ReadFailure):
        return _unread(native)
    write = following(tracker.reading.config, native, title)
    failure = edits.apply(tracker, issue, write) if write is not None else None
    return _failed(failure, 0) if failure is not None else None


def _following(
    tracker: Tracker, home: Snapshot, change: Change, opened_id: IssueId
) -> Refused | None:
    after = home.with_(change.observation)
    planned = change.observation.id()
    failed: Refused | None = None
    for follower in followers(tracker.reading.flow, after.graph.issues, change):
        issue = opened_id if follower.issue.id == planned else follower.issue.id
        refused = _followed(tracker, issue, follower.title)
        failed = failed if failed is not None else refused
    return failed


def _afterwards(
    tracker: Tracker, home: Snapshot, change: Change, made: IssueId
) -> Refused | None:
    noted = _noted(tracker, made, change)
    if noted is not None:
        return noted
    return _following(tracker, home, change, made)


def write(
    tracker: Tracker, home: Snapshot, change: Change
) -> IssueId | Refused | Unfinished:
    repository = tracker.issues.repository
    if not tracker.issues.writes:
        return Refused(
            f"the credential of {repository.owner}/{repository.name} doesn't write issues"
        )
    made = (
        _opened(tracker, change) if change.created else _edited(tracker, change)
    )
    if isinstance(made, Refused | Unfinished):
        return made
    failed = _afterwards(tracker, home, change, made)
    if failed is None:
        return made
    return Unfinished(made, failed) if change.created else failed
