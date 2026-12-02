lazy from collections.abc import Mapping, Sequence

from pydantic_core import to_json

from home.core.issue.model import (
    Bool,
    ChecklistItem,
    Datum,
    Entry,
    Issue,
    LogEvent,
    Note,
    NoteEvent,
    Section,
    Stage,
    Status,
    Text,
    Texts,
)
from home.core.issue.observation import (
    Deleted,
    Invalid,
    IssueState,
    Locator,
    Observation,
    Unavailable,
    Unreadable,
    Valid,
)
lazy from home.core.clock import UnixMillis
lazy from home.core.flow.findings import Finding
lazy from home.core.issue_ids import IssueKey

type Tree = Mapping[str, Tree] | Sequence[Tree] | str | int | bool | None


def _millis(moment: UnixMillis | None) -> int | None:
    return moment.value if moment is not None else None


def _datum(datum: Datum) -> Tree:
    match datum:
        case Text(value):
            return value
        case Texts(values):
            return list(values)
        case Bool(flag):
            return flag


def _event(event: LogEvent) -> Tree:
    match event:
        case NoteEvent():
            return "Note"
        case Stage(before, to):
            return {"Stage": {"from": before, "to": to}}
        case Status(before, to):
            return {"Status": {"from": before, "to": to}}


def _entry(entry: Entry) -> Tree:
    return {
        "at": entry.at,
        "by": entry.by,
        "event": _event(entry.event),
        "text": entry.text,
    }


def _key(key: IssueKey) -> Tree:
    return {"project": str(key.project), "id": str(key.id)}


def _section(section: Section) -> Tree:
    return {"heading": section.heading, "text": section.text}


def _item(item: ChecklistItem) -> Tree:
    return {"done": item.done, "text": item.text}


def _note(note: Note) -> Tree:
    return {
        "id": note.id,
        "author": note.author,
        "created": note.created.value,
        "text": note.text,
    }


def _issue(issue: Issue) -> Tree:
    return {
        "id": str(issue.id),
        "project": str(issue.project),
        "created": _millis(issue.created),
        "title": issue.title,
        "kind": issue.kind,
        "status": issue.status,
        "stage": issue.stage,
        "fields": {name: _datum(datum) for name, datum in issue.fields.items()},
        "links": {
            name: [_key(key) for key in keys]
            for name, keys in issue.links.items()
        },
        "body": issue.body,
        "sections": [_section(section) for section in issue.sections],
        "checklist": [_item(item) for item in issue.checklist],
        "log": [_entry(entry) for entry in issue.log],
        "notes": [_note(note) for note in issue.notes],
        "branch": issue.branch,
    }


def _unreadable(record: Unreadable) -> Tree:
    return {
        "id": str(record.id),
        "project": str(record.project),
        "title": record.title,
        "body": record.body,
        "created": _millis(record.created),
        "reason": record.reason,
    }


def _state(state: IssueState) -> Tree:
    match state:
        case Valid(issue, body):
            return {"Valid": {"issue": _issue(issue), "body": body.text()}}
        case Invalid(record):
            return {"Invalid": _unreadable(record)}
        case Unavailable(record):
            return {"Unavailable": _unreadable(record)}
        case Deleted(record):
            return {"Deleted": _unreadable(record)}


def _locator(locator: Locator | None) -> Tree:
    return (
        {
            "repository": locator.repository,
            "url": locator.url,
            "addresses": dict(locator.addresses),
        }
        if locator is not None
        else None
    )


def _finding(finding: Finding) -> Tree:
    return {
        "severity": finding.severity.value,
        "subject": finding.subject,
        "message": finding.message,
    }


def _observation(record: Observation) -> Tree:
    return {
        "state": _state(record.state),
        "locator": _locator(record.locator),
        "revision": record.revision,
        "findings": [_finding(finding) for finding in record.findings],
        "flow_findings": [
            _finding(finding) for finding in record.flow_findings
        ],
    }


def _printed(tree: Tree) -> str:
    return f"{to_json(tree, indent=2).decode()}\n"


def listing(records: Sequence[Observation]) -> str:
    return _printed({"records": [_observation(record) for record in records]})


def shown(record: Observation) -> str:
    return _printed({"record": _observation(record)})
