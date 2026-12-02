from dataclasses import dataclass
lazy from collections.abc import Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import debug_quoted
from home.core.flow.change import MutationRelate, MutationSet
from home.core.flow.findings import Finding
from home.core.flow.snapshot import named, subject
from home.core.flow.vocabulary import Role, Severity, Shape
from home.core.milestone.root import FIELD, Kept, State, Tally, followed, own
from home.core.milestone.root import named as named_milestone
from home.core.refusal import Refused
lazy from home.core.flow.change import Change, Mutation
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.flow.vocabulary import Flow
lazy from home.core.ids import ProjectId
lazy from home.core.issue.model import Issue
lazy from home.core.issue_ids import IssueKey
lazy from home.core.milestone.root import Record


@dataclass(frozen=True, slots=True)
class Membership:
    project: ProjectId
    title: str


@dataclass(frozen=True, slots=True)
class Follower:
    issue: Issue
    title: str | None


def _holder(flow: Flow, issues: Sequence[Issue], issue: Issue) -> Issue | None:
    key = followed(flow, issue)
    if key is None:
        return issue
    return next(
        (
            held
            for held in issues
            if held.project == key.project and held.id == key.id
        ),
        None,
    )


def membership_of(
    flow: Flow, issues: Sequence[Issue], issue: Issue
) -> Membership | None:
    match _holder(flow, issues, issue):
        case None:
            return None
        case holder:
            title = own(holder)
            return (
                Membership(holder.project, title) if title is not None else None
            )


def _hierarchy(flow: Flow, issue: Issue, name: str) -> bool:
    return any(
        relation.shape is Shape.HIERARCHY
        and relation.name == name
        and relation.starts_from(issue.kind)
        for relation in flow.relations
    )


def _reparents(flow: Flow, changed: Issue, mutation: Mutation) -> bool:
    match mutation:
        case MutationRelate(relation=name) | MutationSet(field=name):
            return _hierarchy(flow, changed, name)
        case _:
            return False


def _follows(
    flow: Flow, issue: Issue, project: ProjectId, identity: object
) -> bool:
    key = followed(flow, issue)
    return key is not None and key.project == project and key.id == identity


def _follows_own_project(flow: Flow, issue: Issue) -> bool:
    key = followed(flow, issue)
    return key is None or key.project == issue.project


def _title_of(flow: Flow, issues: Sequence[Issue], issue: Issue) -> str | None:
    membership = membership_of(flow, issues, issue)
    return membership.title if membership is not None else None


def followers(
    flow: Flow, issues: Sequence[Issue], change: Change
) -> FrozenList[Follower]:
    project = change.observation.project()
    identity = change.observation.id()
    changed = next(
        (
            held
            for held in issues
            if held.project == project and held.id == identity
        ),
        None,
    )
    if changed is None:
        return FrozenList()
    reparented = any(
        _reparents(flow, changed, mutation) for mutation in change.mutations
    )
    milestoned = any(
        isinstance(mutation, MutationSet) and mutation.field == FIELD
        for mutation in change.mutations
    )
    children = [
        held
        for held in issues
        if milestoned and _follows(flow, held, project, identity)
    ]
    candidates = [*([changed] if reparented else []), *children]
    return FrozenList(
        Follower(issue, _title_of(flow, issues, issue))
        for issue in candidates
        if _follows_own_project(flow, issue)
    )


def members(
    flow: Flow, issues: Sequence[Issue], project: ProjectId, title: str
) -> FrozenList[Issue]:
    wanted = Membership(project, title)
    return FrozenList(
        issue
        for issue in issues
        if membership_of(flow, issues, issue) == wanted
    )


def closes(flow: Flow, issue: Issue) -> bool:
    return flow.role(issue) in {Role.TERMINAL, Role.DROPPED}


def tallied(
    flow: Flow, issues: Sequence[Issue], project: ProjectId
) -> FrozenOrderedDict[str, Tally]:
    counted = [
        (found.title, closes(flow, issue))
        for issue in issues
        for found in [membership_of(flow, issues, issue)]
        if found is not None and found.project == project
    ]
    titles = sorted(dict.fromkeys(title for title, _ in counted))
    return FrozenOrderedDict(
        (
            title,
            Tally(
                open=sum(
                    1 for at, closed in counted if at == title and not closed
                ),
                closed=sum(
                    1 for at, closed in counted if at == title and closed
                ),
            ),
        )
        for title in titles
    )


def _unreadable(reason: str) -> str:
    return f"its milestones can't be read: {reason}"


def _own_of_child(
    home: Snapshot, flow: Flow, issues: Sequence[Issue], issue: Issue
) -> str | None:
    parent = followed(flow, issue)
    return (
        _follow_message(home, issues, parent)
        if own(issue) is not None
        else None
    )


def _follow_message(
    home: Snapshot, issues: Sequence[Issue], parent: IssueKey | None
) -> str | None:
    if parent is None:
        return None
    kind = next(
        (
            held.kind
            for held in issues
            if held.project == parent.project and held.id == parent.id
        ),
        "parent",
    )
    return f"follows the milestone of its {kind} {subject(home, parent.project, parent.id)} and takes none of its own"


def _titled_refusal(
    home: Snapshot,
    issue: Issue,
    title: str,
    held: FrozenList[Record] | Refused | None,
) -> str | None:
    match held:
        case None:
            return None
        case Refused(reason):
            return _unreadable(reason)
        case FrozenList() as records:
            found = named_milestone(named(home, issue.project), records, title)
            return found.reason if isinstance(found, Refused) else None


def refusal(
    home: Snapshot, issue: Issue, held: FrozenList[Record] | Refused | None
) -> str | None:
    match own(issue), home.flow:
        case None, _:
            return None
        case title, Refused():
            return _titled_refusal(home, issue, title, held)
        case title, flow:
            problem = _own_of_child(home, flow, home.graph.issues, issue)
            if problem is not None:
                return f"{subject(home, issue.project, issue.id)} {problem}"
            return _titled_refusal(home, issue, title, held)


def _held_findings(
    home: Snapshot, issue: Issue, title: str, kept: Sequence[Kept]
) -> list[Finding]:
    at = subject(home, issue.project, issue.id)
    project = named(home, issue.project)
    held = next((held for held in kept if held.project == issue.project), None)
    match held:
        case None:
            return []
        case Kept(milestones=Refused(reason)):
            return [Finding(Severity.ERROR, project, _unreadable(reason))]
        case Kept(milestones=FrozenList() as records):
            problem = named_milestone(project, records, title)
            return (
                [Finding(Severity.ERROR, at, problem.reason)]
                if isinstance(problem, Refused)
                else []
            )
        case _:
            return []


def _issue_findings(
    home: Snapshot,
    flow: Flow,
    issues: Sequence[Issue],
    issue: Issue,
    kept: Sequence[Kept],
) -> list[Finding]:
    title = own(issue)
    if title is None:
        return []
    problem = _own_of_child(home, flow, issues, issue)
    if problem is not None:
        at = subject(home, issue.project, issue.id)
        return [Finding(Severity.ERROR, at, problem)]
    return _held_findings(home, issue, title, kept)


def _closed_findings(
    home: Snapshot, flow: Flow, issues: Sequence[Issue], held: Kept
) -> list[Finding]:
    if isinstance(held.milestones, Refused):
        return []
    found: list[Finding] = []
    for record in held.milestones:
        if record.milestone.state is not State.CLOSED:
            continue
        title = record.milestone.title
        at = f"{named(home, held.project)} milestone {debug_quoted(title)}"
        found.extend(
            Finding(
                Severity.WARN,
                at,
                f"is closed but {subject(home, issue.project, issue.id)} is still open",
            )
            for issue in members(flow, issues, held.project, title)
            if not closes(flow, issue)
        )
    return found


def findings(home: Snapshot, kept: Sequence[Kept]) -> FrozenList[Finding]:
    flow = home.flow
    if isinstance(flow, Refused):
        return FrozenList()
    issues = home.graph.issues
    found = [
        finding
        for issue in issues
        for finding in _issue_findings(home, flow, issues, issue, kept)
    ]
    found.extend(
        finding
        for held in kept
        for finding in _closed_findings(home, flow, issues, held)
    )
    return FrozenList(found)
