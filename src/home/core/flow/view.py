from dataclasses import dataclass
lazy from collections.abc import Iterable

from ordered import FrozenList

from home.core.flow.snapshot import Snapshot, named, subject
from home.core.issue.model import Issue, issue_text
from home.core.refusal import Refused
lazy from home.core.ids import ProjectId
lazy from home.core.issue.observation import Observation

MILESTONE = "milestone"

UNREADABLE = "unreadable"

SEPARATOR = "  "


@dataclass(frozen=True, slots=True)
class Filters:
    project: ProjectId | None = None
    status: str | None = None
    stage: str | None = None
    kind: str | None = None
    milestone: str | None = None
    label: str | None = None
    assignee: str | None = None

    def narrowed(self) -> bool:
        return any((
            self.status,
            self.stage,
            self.kind,
            self.milestone,
            self.label,
            self.assignee,
        ))


def _same(wanted: str | None, held: str | None) -> bool:
    return wanted is None or (
        held is not None and wanted.casefold() == held.casefold()
    )


def _among(wanted: str | None, held: Iterable[str]) -> bool:
    return wanted is None or any(_same(wanted, each) for each in held)


def _matches(filters: Filters, issue: Issue) -> bool:
    return (
        _same(filters.status, issue.status)
        and _same(filters.stage, issue.stage)
        and _same(filters.kind, issue.kind)
        and _same(filters.milestone, issue_text(issue, MILESTONE))
        and _among(filters.label, issue.labels)
        and _among(filters.assignee, issue.assignees)
    )


def _kept(filters: Filters, record: Observation) -> bool:
    issue = record.issue()
    if issue is None:
        return not filters.narrowed()
    return _matches(filters, issue)


def selected(home: Snapshot, filters: Filters) -> FrozenList[Observation]:
    return FrozenList(
        record
        for project in home.listing.projects
        if filters.project in {None, project.key}
        for record in home.listed(project.key)
        if _kept(filters, record)
    )


def _row(home: Snapshot, record: Observation) -> FrozenList[str]:
    issue = record.issue()
    project = named(home, record.project())
    if issue is None:
        return FrozenList((project, str(record.id()), "", "", UNREADABLE, ""))
    return FrozenList((
        project,
        str(issue.id),
        issue.kind,
        issue.stage or "",
        issue.status,
        issue.title,
    ))


def _aligned(rows: FrozenList[FrozenList[str]]) -> str:
    widths = FrozenList(
        max(map(len, column)) for column in zip(*rows, strict=True)
    )
    return "".join(
        SEPARATOR.join(
            cell.ljust(width) for cell, width in zip(row, widths, strict=True)
        ).rstrip()
        + "\n"
        for row in rows
    )


def table(
    home: Snapshot, records: FrozenList[Observation], project: ProjectId | None
) -> str:
    header = FrozenList((
        "project",
        "number",
        "kind",
        "stage",
        "status",
        "title",
    ))
    rows = FrozenList((header, *(_row(home, record) for record in records)))
    unread = ", ".join(
        named(home, each)
        for each in home.partial
        if project is None or each == project
    )
    missed = f"not read: {unread}\n" if unread else ""
    return (_aligned(rows) if records else "no issues\n") + missed


def _links(home: Snapshot, issue: Issue) -> FrozenList[str]:
    return FrozenList(
        f"{name}: {', '.join(subject(home, key.project, key.id) for key in keys)}"
        for name, keys in issue.links.items()
        if keys
    )


def _lines(home: Snapshot, issue: Issue, url: str | None) -> FrozenList[str]:
    stage = f"  stage {issue.stage}" if issue.stage else ""
    milestone = issue_text(issue, MILESTONE)
    return FrozenList(
        line
        for line in (
            f"{subject(home, issue.project, issue.id)}  {issue.title}",
            f"kind {issue.kind}{stage}  status {issue.status}",
            f"milestone: {milestone}" if milestone else "",
            f"labels: {', '.join(issue.labels)}" if issue.labels else "",
            f"assignees: {', '.join(issue.assignees)}"
            if issue.assignees
            else "",
            *_links(home, issue),
            f"url: {url}" if url else "",
        )
        if line
    )


def readable(home: Snapshot, record: Observation) -> str:
    match record.editable():
        case Refused(reason):
            return f"{subject(home, record.project(), record.id())}  {reason}\n"
        case (issue, _):
            pass
    url = record.locator.url if record.locator is not None else None
    findings = (
        f"  {finding.severity.value}  {finding.message}"
        for finding in record.findings + record.flow_findings
    )
    return "".join(
        f"{line}\n" for line in (*_lines(home, issue, url), *findings)
    )
