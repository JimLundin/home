from pathlib import Path
from typing import TYPE_CHECKING
lazy from collections.abc import Callable

lazy from ordered import FrozenList

from home.core.backend.root import debug_quoted
from home.core.milestone.membership import tallied
from home.core.milestone.root import (
    AskedClose,
    AskedList,
    AskedNew,
    AskedShow,
    Record,
    closed,
    listing_of,
    listing_wire,
    milestone_wire,
    named,
    opened,
)
from home.core.refusal import Refused
from home.shell import files
from home.shell.github import milestones
from home.shell.github.issues import Tracker

if TYPE_CHECKING:
    from home.core.flow.snapshot import Snapshot
    from home.core.milestone.root import Asked
    from home.core.project import Project

type Connect = Callable[[Snapshot, Project], Tracker | Refused]


def _unknown(home: Snapshot, name: str) -> Refused:
    first = next(iter(home.listing.problems), None)
    return Refused(
        first if first is not None else f"unknown project {debug_quoted(name)}"
    )


def _description(file: str | None) -> str | Refused:
    if file is None:
        return ""
    match files.text(Path(file)):
        case Refused(reason):
            return Refused(f"{file}: {reason}")
        case content:
            return content


def _listed(
    home: Snapshot, held: FrozenList[Record], project: Project
) -> str | Refused:
    match home.flow:
        case Refused() as refused:
            return refused
        case flow:
            tallies = tallied(flow, home.graph.issues, project.key)
            return f"{listing_wire(listing_of(held, tallies)).model_dump_json(indent=2)}\n"


def _shown(
    project: Project, held: FrozenList[Record], title: str
) -> str | Refused:
    match named(project.name, held, title):
        case Refused() as refused:
            return refused
        case record:
            return f"{milestone_wire(record.milestone).model_dump_json(indent=2)}\n"


def _new(
    project: Project,
    tracker: Tracker,
    held: FrozenList[Record],
    asked: AskedNew,
) -> str | Refused:
    description = _description(asked.file)
    if isinstance(description, Refused):
        return description
    milestone = opened(project.name, held, asked.title, asked.due, description)
    if isinstance(milestone, Refused):
        return milestone
    made = milestones.open_milestone(tracker.issues, milestone)
    if isinstance(made, Refused):
        return made
    return f"wrote {project.name} milestone {debug_quoted(milestone.title)}\n"


def _close(
    project: Project,
    tracker: Tracker,
    held: FrozenList[Record],
    asked: AskedClose,
) -> str | Refused:
    found = named(project.name, held, asked.title)
    if isinstance(found, Refused):
        return found
    closing = closed(found)
    if isinstance(closing, Refused):
        return closing
    saved = milestones.save(tracker.issues, closing)
    if saved is not None:
        return saved
    return f"closed {project.name} milestone {debug_quoted(closing.milestone.title)}\n"


def _dispatched(
    home: Snapshot,
    project: Project,
    tracker: Tracker,
    held: FrozenList[Record],
    asked: Asked,
) -> str | Refused:
    match asked:
        case AskedList():
            return _listed(home, held, project)
        case AskedShow(title=title):
            return _shown(project, held, title)
        case AskedNew():
            return _new(project, tracker, held, asked)
        case AskedClose():
            return _close(project, tracker, held, asked)


def _answer(home: Snapshot, asked: Asked, connect: Connect) -> str | Refused:
    project = home.project(asked.project)
    if project is None:
        return _unknown(home, asked.project)
    tracker = connect(home, project)
    if isinstance(tracker, Refused):
        return tracker
    held = milestones.listed(tracker.issues)
    if isinstance(held, Refused):
        return held
    return _dispatched(home, project, tracker, held, asked)


def answered(home: Snapshot, asked: Asked, connect: Connect) -> tuple[str, int]:
    match _answer(home, asked, connect):
        case Refused(reason):
            return f"home: {reason}\n", 1
        case text:
            return text, 0
