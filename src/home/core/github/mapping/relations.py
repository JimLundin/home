from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import debug_quoted
from home.core.flow.findings import Finding
from home.core.github.mapping.read import Reading, problem, warning
from home.core.github.native import Native, Record, native_key
from home.core.issue_ids import IssueKey, said_from
lazy from home.core.github.access import Repositories
lazy from home.core.ids import ProjectId

if TYPE_CHECKING:
    from home.core.flow.vocabulary import Relation

PARENT = "parent"

BLOCKED_BY = "blocked_by"


@dataclass(frozen=True, slots=True)
class Relations:
    links: FrozenOrderedDict[str, FrozenList[IssueKey]] = field(
        default_factory=FrozenOrderedDict[str, FrozenList[IssueKey]]
    )
    findings: FrozenList[Finding] = field(default_factory=FrozenList[Finding])


def _native_edges(name: str, record: Record) -> FrozenList[Native]:
    if name == PARENT and record.parent is not None:
        return FrozenList((record.parent,))
    if name == BLOCKED_BY and record.blocked_by is not None:
        return record.blocked_by
    return FrozenList()


def _resolved(
    name: str,
    edges: FrozenList[Native],
    project: ProjectId,
    repositories: Repositories,
    subject: str,
) -> tuple[FrozenList[IssueKey], FrozenList[Finding]]:
    targets: list[IssueKey] = []
    findings: list[Finding] = []
    for edge in edges:
        target = native_key(edge, project, repositories)
        if target is not None:
            targets.append(target)
        else:
            findings.append(
                warning(
                    subject,
                    f"relation {debug_quoted(name)} names {edge}, in a repository no project tracks",
                )
            )
    return FrozenList(targets), FrozenList(findings)


def _cardinality(
    relation: Relation,
    targets: FrozenList[IssueKey],
    project: ProjectId,
    subject: str,
) -> FrozenList[Finding]:
    if relation.many or len(targets) <= 1:
        return FrozenList()
    said = ", ".join(said_from(target, project) for target in targets)
    return FrozenList((
        problem(
            subject,
            f"relation {debug_quoted(relation.name)} names more than one issue: {said}",
        ),
    ))


def _merged(
    native: FrozenList[IssueKey], footer: FrozenList[IssueKey]
) -> FrozenList[IssueKey]:
    merged = list(native)
    for target in footer:
        if target not in merged:
            merged.append(target)
    return FrozenList(merged)


def relations_read(
    record: Record,
    reading: Reading,
    footer: FrozenOrderedDict[str, FrozenList[IssueKey]],
) -> Relations:
    links: list[tuple[str, FrozenList[IssueKey]]] = []
    findings: list[Finding] = []
    for relation in reading.flow.relations:
        native, unreached = _resolved(
            relation.name,
            _native_edges(relation.name, record),
            reading.project,
            reading.repositories,
            reading.subject,
        )
        targets = _merged(native, footer.get(relation.name, FrozenList()))
        findings.extend(unreached)
        findings.extend(
            _cardinality(relation, targets, reading.project, reading.subject)
        )
        if targets:
            links.append((relation.name, targets))
    return Relations(FrozenOrderedDict(sorted(links)), FrozenList(findings))
