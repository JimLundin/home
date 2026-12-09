from dataclasses import dataclass
lazy from collections.abc import Iterable

from ordered import FrozenList

from home.core.flow.change import Change, MutationComment, MutationRelate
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
from home.core.refusal import Refused
from home.shell.github import comments, edits, relations
from home.shell.github import opening as opened
lazy from home.core.github.mapping.relate import Step
lazy from home.core.issue.comment import SendFailure
lazy from home.core.issue.native import IssueWrite
lazy from home.shell.github.issues import Tracker

MOST_RELATION_STEPS = 16

RELATION_LAG: FrozenList[float] = FrozenList((0.5, 1.0, 2.0))

UNKNOWN = "the outcome of the write is unknown; read the issue and rerun the command if it did not land"


@dataclass(frozen=True, slots=True)
class Unfinished:
    opened: IssueId
    refused: Refused


def _unread(failure: ReadFailure) -> Refused:
    return Refused(f"could not read the issue's comments: {failure}")


def _unable(refused: Refused) -> Refused:
    return Refused(f"the tracker can't make the change: {refused.reason}")


def failed(failure: SendFailure, applied: int | None = None) -> Refused:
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
            return failed(failure, done)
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
        case _ if _lagging(planned, sent):
            return Refused(UNKNOWN)
        case _:
            return None


def _lagging(planned: FrozenList[Step] | Unrelatable, sent: str | None) -> bool:
    match planned:
        case ReadFailure() | Unheld():
            return False
        case _:
            return any(step.effect == sent for step in planned)


def _caught_up(
    tracker: Tracker, issue: IssueId, relation: RelationChange, sent: str | None
) -> FrozenList[Step] | Unrelatable:
    planned = relations.relating(tracker, issue, relation)
    for delay in RELATION_LAG:
        if not _lagging(planned, sent):
            return planned
        tracker.pause(delay)
        planned = relations.relating(tracker, issue, relation)
    return planned


def _related(
    tracker: Tracker, issue: IssueId, relation: RelationChange
) -> Refused | None:
    sent: str | None = None
    for _ in range(MOST_RELATION_STEPS):
        planned = _caught_up(tracker, issue, relation, sent)
        stalled = _stalled(planned, sent)
        if stalled is not None:
            return stalled
        if not planned or isinstance(planned, ReadFailure | Unheld):
            return None
        step = next(iter(planned))
        failure = relations.relate(tracker, issue, step)
        if failure is not None:
            return failed(failure)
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


def _posted(tracker: Tracker, issue: IssueId, text: str) -> Refused | None:
    sent = comments.send(tracker.issues, issue, CommentCreate(text))
    return None if isinstance(sent, Comment) else failed(sent)


def _commented(
    tracker: Tracker, issue: IssueId, change: Change
) -> Refused | None:
    return _first_refusal(
        _posted(tracker, issue, mutation.text)
        for mutation in change.mutations
        if isinstance(mutation, MutationComment)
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
            return failed(failure)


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
    planned = _current(tracker, change)
    if isinstance(planned, Refused):
        return planned
    applied = _applied(tracker, issue, planned)
    refused = (
        applied if applied is not None else _relations(tracker, issue, change)
    )
    return refused if refused is not None else issue


def write(tracker: Tracker, change: Change) -> IssueId | Refused | Unfinished:
    made = (
        _opened(tracker, change) if change.created else _edited(tracker, change)
    )
    if isinstance(made, Refused | Unfinished):
        return made
    failed = _commented(tracker, made, change)
    if failed is None:
        return made
    return Unfinished(made, failed) if change.created else failed
