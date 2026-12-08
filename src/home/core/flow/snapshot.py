from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ordered import FrozenList, FrozenOrderedSet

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
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Observation,
    Unreadable,
    Valid,
)
from home.core.issue_ids import IssueId, IssueKey
from home.core.refusal import Refused
from home.core.tracker import Unread, ids_of
lazy from home.core.issue.model import Issue

if TYPE_CHECKING:
    from home.core.project import Listing, Project
    from home.core.tracker import Ids


@dataclass(frozen=True, slots=True)
class Inputs:
    flow: Flow | Refused
    projects: Listing
    issues: FrozenList[Observation] = field(
        default_factory=FrozenList[Observation]
    )


def _graphed(record: Observation) -> Issue | Problem | None:
    match record.state:
        case Deleted():
            return None
        case _:
            issue = record.issue()
            return issue if issue is not None else record.problem()


def _validated(flow: Flow, record: Observation) -> Observation:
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


def _found(flow: Flow, graph: Graph, record: Observation) -> Observation:
    subject = str(record.id())
    errors = FrozenList(
        Finding(Severity.ERROR, subject, str(problem))
        for problem in graph.problems
        if problem.record == subject and problem.project == record.project()
    )
    issue = record.issue()
    if issue is None:
        return replace(record, flow_findings=errors)
    moving = Move(issue, issue)
    checked = of_issue(flow, graph.issues, issue, moving, subject)
    return replace(record, flow_findings=errors + checked)


def _observed(
    flow: Flow, records: FrozenList[Observation], held: Held
) -> tuple[FrozenList[Observation], Graph]:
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


def creation_order(observation: Observation) -> tuple[bool, int, IssueId]:
    created = observation.created()
    return (
        created is None,
        created.value if created is not None else 0,
        observation.id(),
    )


@dataclass(frozen=True, slots=True)
class Snapshot:
    flow: Flow | Refused
    listing: Listing
    records: FrozenList[Observation]
    graph: Graph
    ids: Ids
    partial: FrozenOrderedSet[ProjectId]

    def _holding(
        self,
        records: FrozenList[Observation],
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
            if record.project() != project or record.id() != identity
        )
        return self._holding(others + FrozenList((observation,)), self.partial)

    def with_each(self, observations: FrozenList[Observation]) -> Snapshot:
        kept = FrozenOrderedSet(
            (observation.project(), observation.id())
            for observation in observations
        )
        others = FrozenList(
            record
            for record in self.records
            if (record.project(), record.id()) not in kept
        )
        return self._holding(others + observations, self.partial)

    def cataloged(
        self, project: ProjectId, records: FrozenList[Observation] | Refused
    ) -> Snapshot:
        others = FrozenList(
            record for record in self.records if record.project() != project
        )
        match records:
            case Refused():
                return self._holding(
                    others, FrozenOrderedSet(sorted((*self.partial, project)))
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
                if record.project() == project and record.id() == identity
            ),
            None,
        )

    def listed(self, project: ProjectId) -> FrozenList[Observation]:
        return FrozenList(
            sorted(
                (
                    record
                    for record in self.records
                    if record.project() == project
                ),
                key=creation_order,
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
        graph,
        ids_of(inputs.projects.projects),
        FrozenOrderedSet(),
    )


def named(home: Snapshot, project: ProjectId) -> str:
    known = next(
        (known for known in home.listing.projects if known.key == project), None
    )
    return known.name if known is not None else str(project)


def subject(home: Snapshot, project: ProjectId, stem: object) -> str:
    return f"{named(home, project)} {stem}"


def slashed(home: Snapshot, text: str) -> tuple[str, str] | None:
    project, separator, identity = text.partition("/")
    if separator and identity and home.project(project) is not None:
        return (project, identity)
    return None


def untracked(home: Snapshot, project: ProjectId) -> Refused | None:
    if project in home.ids.tracked:
        return None
    return Refused(Unread.UNTRACKED.said(named(home, project), ""))


def issue_id_named(
    home: Snapshot, project: ProjectId, called: str, text: str
) -> IssueId | Refused:
    read = home.ids.read(project, text)
    if isinstance(read, IssueId):
        return read
    said_so = read.said(called, text)
    pair = slashed(home, text)
    if pair is None:
        return Refused(said_so)
    other, identity = pair
    return Refused(
        f'{said_so}: name another project\'s issue as <project> <id>, like "{other} {identity}"'
    )


def aimed_at(
    home: Snapshot, aimed: ProjectId | None
) -> tuple[FrozenList[Project], FrozenList[ProjectId]]:
    tracked = FrozenList(
        project
        for project in home.listing.projects
        if project.key in home.ids.tracked
    )
    return (
        FrozenList(
            project
            for project in tracked
            if aimed is None or project.key == aimed
        ),
        FrozenList(
            project.key
            for project in tracked
            if aimed is not None and project.key != aimed
        ),
    )


def linked_elsewhere(
    home: Snapshot, aimed: ProjectId
) -> FrozenList[tuple[Project, FrozenList[IssueId]]]:
    targets = dict.fromkeys(
        target
        for issue in home.graph.issues
        if issue.project == aimed
        for keys in issue.links.values()
        for target in keys
        if target.project != aimed
    )
    return FrozenList(
        (
            project,
            FrozenList(
                target.id for target in targets if target.project == project.key
            ),
        )
        for project in home.listing.projects
        if any(target.project == project.key for target in targets)
    )


def linked_within(home: Snapshot, key: IssueKey) -> FrozenList[IssueId]:
    held = FrozenOrderedSet(
        record.id()
        for record in home.records
        if record.project() == key.project
    )
    targets = dict.fromkeys(
        target.id
        for issue in home.graph.issues
        if issue.project == key.project and issue.id == key.id
        for keys in issue.links.values()
        for target in keys
        if target.project == key.project and target.id not in held
    )
    return FrozenList(targets)


def tracked_keys(home: Snapshot) -> FrozenList[ProjectId]:
    return FrozenList(
        project.key
        for project in home.listing.projects
        if project.key in home.ids.tracked
    )
