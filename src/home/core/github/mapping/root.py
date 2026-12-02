from dataclasses import dataclass, replace

from ordered import FrozenList

from home.core.flow.findings import Finding
from home.core.flow.graph import branch_of, validate
from home.core.flow.vocabulary import FieldRole, Flow, Severity
from home.core.github.configuration import Configuration, load
from home.core.github.mapping import read
from home.core.github.mapping.footer import Footer, footer_read
from home.core.github.mapping.milestone import overlay
from home.core.github.mapping.relations import Relations, relations_read
from home.core.github.notes import notes_read
from home.core.github.number import ADAPTER
from home.core.issue.body import body_of
from home.core.issue.model import Issue, datum_text
from home.core.issue.native import revision
from home.core.issue.observation import (
    Observation,
    Unreadable,
    Valid,
    observation_invalid,
    observation_mapped,
)
from home.core.refusal import Refused
lazy from home.core.backend.root import Selection
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.github.mapping.read import Reading
lazy from home.core.github.native import Record
lazy from home.core.issue.comment import Comment
lazy from home.core.project import Project

AUTHORITY = "https://api.github.com"


@dataclass(frozen=True, slots=True)
class TrackerMapping:
    selection: Selection
    flow: Flow
    mapping: Configuration


@dataclass(frozen=True, slots=True)
class Selected:
    project: Project
    tracker: TrackerMapping | None


def _declared_branch(flow: Flow, issue: Issue) -> str | None:
    declared = flow.field_with(issue.kind, FieldRole.BRANCH)
    datum = issue.fields.get(declared.name) if declared is not None else None
    return datum_text(datum) if datum is not None else None


def _issue(
    record: Record,
    reading: Reading,
    status: read.StatusRead,
    footer: Footer,
    relations: Relations,
) -> Issue:
    kind = read.kind(reading.flow, record.native)
    held = Issue(
        id=record.id,
        project=reading.project,
        created=record.created,
        title=record.native.title,
        kind=kind,
        status=status.name,
        stage=read.stage(record.native),
        fields=read.fields(record, reading, kind, footer.fields),
        links=relations.links,
        body="",
        sections=FrozenList(),
        notes=FrozenList(),
        branch="",
        labels=record.native.labels,
        assignees=record.native.assignees,
    )
    branched = replace(
        held, branch=branch_of(record.id, _declared_branch(reading.flow, held))
    )
    return overlay(reading.flow, reading.config, record.native, branched)


def _first_error(entries: FrozenList[Finding]) -> Finding | None:
    return next(
        (entry for entry in entries if entry.severity is Severity.ERROR), None
    )


def _observation(
    entries: FrozenList[Finding], issue: Issue, human: str
) -> Observation:
    first = _first_error(entries)
    mapped = (
        observation_invalid(
            Unreadable(
                issue.id,
                issue.project,
                issue.title,
                human,
                issue.created,
                first.message,
            )
        )
        if first is not None
        else observation_mapped(issue, body_of(human))
    )
    return replace(mapped, findings=entries)


def observe(reading: Reading, record: Record) -> Observation:
    known = replace(reading, subject=f"{reading.project}/{record.id}")
    status = read.status(record.native, known)
    footer = footer_read(record.native.body, known)
    relations = relations_read(record, known, footer.links)
    issue = _issue(record, known, status, footer, relations)
    problem = validate(known.flow, issue)
    invalid = (
        FrozenList((read.problem(known.subject, str(problem)),))
        if problem is not None
        else FrozenList[Finding]()
    )
    entries = status.findings + footer.findings + relations.findings + invalid
    return replace(
        _observation(entries, issue, footer.human),
        locator=record.locator,
        revision=revision(record.native),
    )


def noted(observation: Observation, posted: FrozenList[Comment]) -> Observation:
    match observation.state:
        case Valid(issue, body):
            held = replace(issue, notes=notes_read(posted))
            return replace(observation, state=Valid(held, body))
        case _:
            return observation


def selected(snapshot: Snapshot, name: str) -> Selected | Refused:
    project = snapshot.project(name)
    if project is None:
        problem = next(iter(snapshot.listing.problems), None)
        return Refused(
            problem if problem is not None else f'unknown project "{name}"'
        )
    selection = project.backends.tracker
    if selection is None or selection.adapter != ADAPTER:
        return Selected(project, None)
    flow = snapshot.flow
    if isinstance(flow, Refused):
        return flow
    mapping = load(selection.options, flow, project.key)
    if isinstance(mapping, Refused):
        return mapping
    return Selected(project, TrackerMapping(selection, flow, mapping))
