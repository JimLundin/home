from dataclasses import dataclass, replace
from itertools import groupby
from typing import TYPE_CHECKING

from ordered import FrozenList, FrozenOrderedDict, FrozenOrderedSet

from home.core.flow.eval import Move
from home.core.flow.findings import Finding, of_issue
from home.core.flow.graph import (
    Graph,
    Held,
    HeldAll,
    HeldExcept,
    Problem,
    validate,
)
from home.core.flow.graph import observed as graph_observed
from home.core.flow.vocabulary import Flow, Severity
from home.core.ids import ProjectId, project_id
from home.core.issue.model import Issue, moved_by_tracker
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Observation,
    Unreadable,
    Valid,
    observation_invalid,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused

if TYPE_CHECKING:
    from home.core.project import Listing, Project
    from home.core.tracker import Ids, Issuers

type Recorded = Observation | Problem


@dataclass(frozen=True, slots=True)
class TrackerMarkdown:
    pass


@dataclass(frozen=True, slots=True)
class TrackerConfigured:
    project: Project


type Tracker = TrackerMarkdown | TrackerConfigured

LOCAL_WRITES_DISABLED = "edit this issue in the configured tracker; local issue writes are disabled for this project"

LOCAL_WRITES_NEED_CONFIGURATION = (
    "local issue writes require a valid project configuration"
)


@dataclass(frozen=True, slots=True)
class Inputs:
    flow: Flow | Refused
    projects: Listing
    issues: FrozenList[Recorded]
    unread: FrozenList[str]
    issuers: Issuers


def _graphed(record: Recorded) -> Issue | Problem | None:
    match record:
        case Problem():
            return record
        case Observation(state=Deleted()):
            return None
        case Observation():
            issue = record.issue()
            return issue if issue is not None else record.problem()


def _validated(flow: Flow, record: Recorded) -> Recorded:
    match record:
        case Observation(state=Valid(issue, body)):
            problem = validate(flow, issue)
            if problem is None:
                return record
            unreadable = Unreadable(
                issue.id,
                issue.project,
                issue.title,
                body.text(),
                issue.created,
                str(problem),
            )
            return replace(record, state=Invalid(unreadable))
        case _:
            return record


def _found(flow: Flow, graph: Graph, record: Recorded) -> Recorded:
    match record:
        case Problem():
            return record
        case Observation():
            subject = str(record.id())
            errors = FrozenList(
                Finding(Severity.ERROR, subject, str(problem))
                for problem in graph.problems
                if problem.record == subject
                and problem.project == record.project()
            )
            issue = record.issue()
            if issue is None:
                return replace(record, flow_findings=errors)
            before = moved_by_tracker(issue)
            moving = Move(before if before is not None else issue, issue)
            checked = of_issue(flow, graph.issues, issue, moving, subject)
            return replace(record, flow_findings=errors + checked)


def _observed(
    flow: Flow, records: FrozenList[Recorded], held: Held
) -> tuple[FrozenList[Recorded], Graph]:
    validated = FrozenList(_validated(flow, record) for record in records)
    graphed = FrozenList(
        found
        for found in (_graphed(record) for record in validated)
        if found is not None
    )
    graph = graph_observed(flow, graphed, held)
    return (
        FrozenList(_found(flow, graph, record) for record in validated),
        graph,
    )


def _project_of(record: Recorded) -> ProjectId:
    match record:
        case Problem(project=project):
            return project
        case Observation():
            return record.project()


def _record_of(record: Recorded) -> str:
    match record:
        case Problem(record=name):
            return name
        case Observation():
            return str(record.id())


def creation_order(observation: Observation) -> tuple[bool, int, IssueId]:
    created = observation.created()
    return (
        created is None,
        created.value if created is not None else 0,
        observation.id(),
    )


def _unreadable(
    identity: IssueId, project: ProjectId, problem: Problem
) -> Observation:
    return observation_invalid(
        Unreadable(identity, project, None, None, None, str(problem))
    )


@dataclass(frozen=True, slots=True)
class Snapshot:
    flow: Flow | Refused
    listing: Listing
    records: FrozenList[Recorded]
    unread: FrozenList[str]
    graph: Graph
    ids: Ids
    partial: FrozenOrderedSet[ProjectId]

    def _holding(
        self,
        records: FrozenList[Recorded],
        partial: FrozenOrderedSet[ProjectId],
    ) -> Snapshot:
        match self.flow:
            case Refused():
                return replace(
                    self, records=records, graph=Graph(), partial=partial
                )
            case flow:
                kept, graph = _observed(flow, records, HeldExcept(partial))
                return replace(self, records=kept, graph=graph, partial=partial)

    def with_(self, observation: Observation) -> Snapshot:
        identity = observation.id()
        project = observation.project()
        others = FrozenList(
            record
            for record in self.records
            if _project_of(record) != project
            or _record_of(record) != str(identity)
        )
        return self._holding(others + FrozenList((observation,)), self.partial)

    def cataloged(
        self, project: ProjectId, records: FrozenList[Observation] | Refused
    ) -> Snapshot:
        others = FrozenList(
            record for record in self.records if _project_of(record) != project
        )
        match records:
            case Refused():
                return self._holding(
                    others, self.partial | FrozenOrderedSet((project,))
                )
            case _:
                return self._holding(
                    others + records,
                    self.partial - FrozenOrderedSet((project,)),
                )

    def project(self, name: str) -> Project | None:
        identity = project_id(name)
        return next(
            (
                known
                for known in self.listing.projects
                if known.name == name or known.key == identity
            ),
            None,
        )

    def issue(self, project: ProjectId, identity: IssueId) -> Issue | None:
        return next(
            (
                issue
                for issue in self.graph.issues
                if issue.project == project and issue.id == identity
            ),
            None,
        )

    def observation(
        self, project: ProjectId, identity: IssueId
    ) -> Observation | None:
        return next(
            (
                record
                for record in self.records
                if isinstance(record, Observation)
                and record.project() == project
                and record.id() == identity
            ),
            None,
        )

    def reading(self, key: IssueKey) -> Observation | None:
        for record in self.records:
            if _project_of(record) != key.project or _record_of(record) != str(
                key.id
            ):
                continue
            match record:
                case Observation():
                    return record
                case Problem():
                    return _unreadable(key.id, key.project, record)
        return None

    def listed(self, project: ProjectId) -> FrozenList[Observation]:
        listed: list[Observation] = []
        for record in self.records:
            match record:
                case Observation() if record.project() == project:
                    listed.append(record)
                case Problem(project=at) if at == project:
                    identity = self.ids.read(project, record.record)
                    if isinstance(identity, IssueId):
                        listed.append(_unreadable(identity, project, record))
                case _:
                    pass
        return FrozenList(sorted(listed, key=creation_order))

    def issues(self) -> FrozenOrderedDict[ProjectId, FrozenList[Observation]]:
        observations = sorted(
            (
                record
                for record in self.records
                if isinstance(record, Observation)
            ),
            key=lambda observation: observation.project(),
        )
        return FrozenOrderedDict(
            (project, FrozenList(sorted(group, key=creation_order)))
            for project, group in groupby(
                observations, key=lambda observation: observation.project()
            )
        )


def snapshot_of(inputs: Inputs) -> Snapshot:
    match inputs.flow:
        case Refused():
            records, graph = inputs.issues, Graph()
        case flow:
            records, graph = _observed(flow, inputs.issues, HeldAll())
    return Snapshot(
        inputs.flow,
        inputs.projects,
        records,
        inputs.unread,
        graph,
        inputs.issuers.ids(inputs.projects.projects),
        FrozenOrderedSet(),
    )


def named(home: Snapshot, project: ProjectId) -> str:
    known = next(
        (known for known in home.listing.projects if known.key == project), None
    )
    return known.name if known is not None else str(project)


def subject(home: Snapshot, project: ProjectId, stem: object) -> str:
    return f"{named(home, project)} {stem}"


def tracker_of(project: Project) -> Tracker:
    if project.backends.tracker is not None:
        return TrackerConfigured(project)
    return TrackerMarkdown()


def select(home: Snapshot, project: ProjectId) -> Tracker | None:
    known = next(
        (known for known in home.listing.projects if known.key == project), None
    )
    return tracker_of(known) if known is not None else None


def writable(home: Snapshot, project: ProjectId) -> Refused | None:
    match select(home, project):
        case TrackerMarkdown():
            return None
        case TrackerConfigured():
            return Refused(LOCAL_WRITES_DISABLED)
        case None:
            return Refused(LOCAL_WRITES_NEED_CONFIGURATION)
