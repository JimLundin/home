from functools import partial
from typing import TYPE_CHECKING
lazy from collections.abc import Callable, Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.given import Listed
from home.core.flow.snapshot import (
    Snapshot,
    aimed_at,
    linked_elsewhere,
    linked_within,
    named,
    tracked_keys,
)
from home.core.github.access import AccessError, read_failure, repositories_of
from home.core.github.mapping.read import Reading
from home.core.github.mapping.root import TrackerMapping, selected
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.core.tracker import Unread
from home.shell import parallel
from home.shell.github import issues
from home.shell.github.client import Host, connect, connect_board
from home.shell.github.issues import Tracker
lazy from home.core.ids import ProjectId
lazy from home.core.issue.observation import Observation
lazy from home.core.issue_ids import IssueId, IssueKey
lazy from home.core.project import Project

if TYPE_CHECKING:
    type Connect = Callable[[Snapshot, Project], Tracker | Refused]


def _refused(name: str, reason: object) -> Refused:
    return Refused(f"the tracker of {name}: {reason}")


def _access(name: str, error: AccessError) -> Refused:
    return _refused(name, read_failure(error))


def _built(
    home: Snapshot, host: Host, project: Project, mapped: TrackerMapping
) -> Tracker | Refused:
    board = mapped.selection.board
    if board is None:
        return _refused(project.name, "it has no board")
    client = connect(host, mapped.selection)
    if isinstance(client, AccessError):
        return _access(project.name, client)
    boards = connect_board(host, client.repository)
    if isinstance(boards, AccessError):
        return _access(project.name, boards)
    reading = Reading(
        mapped.flow,
        mapped.mapping,
        home.ids,
        repositories_of(home.listing.projects),
        project.key,
    )
    return Tracker(
        client, boards, board, reading, host.endpoint, pause=host.pause
    )


def connected(
    home: Snapshot, host: Host, project: Project
) -> Tracker | Refused:
    chosen = selected(home, project.name)
    if isinstance(chosen, Refused):
        return _refused(project.name, chosen.reason)
    if chosen.tracker is None:
        return Refused(Unread.UNTRACKED.said(named(home, project.key), ""))
    return _built(home, host, project, chosen.tracker)


def _listing(
    project: Project, tracker: Tracker | Refused
) -> FrozenList[Observation] | Refused:
    if isinstance(tracker, Refused):
        return tracker
    found = issues.listing(tracker)
    if isinstance(found, ReadFailure):
        return _refused(project.name, found)
    return found


NOT_AIMED = "not read: the command names another project"


def _catalogue_entry(
    home: Snapshot, connecting: Connect, project: Project
) -> tuple[Project, Tracker | Refused, FrozenList[Observation] | Refused]:
    tracker = connecting(home, project)
    return project, tracker, _listing(project, tracker)


def cataloged(
    home: Snapshot, connecting: Connect, aimed: ProjectId | None = None
) -> tuple[
    Snapshot,
    FrozenList[Listed],
    FrozenOrderedDict[ProjectId, Tracker | Refused],
]:
    read, skipped = aimed_at(home, aimed)
    held = home
    for key in skipped:
        held = held.cataloged(key, Refused(NOT_AIMED))
    entries = parallel.each(partial(_catalogue_entry, home, connecting), read)
    for project, _, found in entries:
        held = held.cataloged(project.key, found)
    return (
        held,
        FrozenList(Listed(project.key, found) for project, _, found in entries),
        FrozenOrderedDict(
            (project.key, tracker) for project, tracker, _ in entries
        ),
    )


def _linked(
    home: Snapshot,
    tracker: Tracker,
    key: IssueKey,
    first: FrozenList[Observation],
) -> FrozenList[Observation] | ReadFailure:
    linked = issues.numbered(tracker, linked_within(home.with_each(first), key))
    if isinstance(linked, ReadFailure):
        return linked
    return first + linked


def _unread(failure: ReadFailure) -> FrozenList[Observation] | ReadFailure:
    return FrozenList() if failure is ReadFailure.UNAVAILABLE else failure


def _gathered(
    home: Snapshot, tracker: Tracker, key: IssueKey
) -> FrozenList[Observation] | ReadFailure:
    found = issues.family(tracker, key.id)
    if isinstance(found, ReadFailure):
        return _unread(found)
    return _linked(home, tracker, key, found)


def _around_listing(
    home: Snapshot, project: Project, tracker: Tracker | Refused, key: IssueKey
) -> FrozenList[Observation] | Refused:
    if isinstance(tracker, Refused):
        return tracker
    found = _gathered(home, tracker, key)
    if isinstance(found, ReadFailure):
        return _refused(project.name, found)
    return found


def around(
    home: Snapshot, connecting: Connect, key: IssueKey
) -> tuple[
    Snapshot,
    FrozenList[Listed],
    FrozenOrderedDict[ProjectId, Tracker | Refused],
]:
    read, _ = aimed_at(home, key.project)
    held = home
    for each in tracked_keys(home):
        held = held.cataloged(each, Refused(NOT_AIMED))
    listed: list[Listed] = []
    built: list[tuple[ProjectId, Tracker | Refused]] = []
    for project in read:
        tracker = connecting(home, project)
        found = _around_listing(home, project, tracker, key)
        held = held.with_each(_kept(found))
        listed.append(Listed(project.key, found))
        built.append((project.key, tracker))
    return held, FrozenList(listed), FrozenOrderedDict(built)


def _kept(found: FrozenList[Observation] | Refused) -> FrozenList[Observation]:
    return FrozenList() if isinstance(found, Refused) else found


def _neighbours(
    home: Snapshot,
    connecting: Connect,
    group: tuple[Project, FrozenList[IssueId]],
) -> FrozenList[Observation]:
    project, wanted = group
    tracker = connecting(home, project)
    if isinstance(tracker, Refused):
        return FrozenList()
    found = issues.numbered(tracker, wanted)
    return FrozenList() if isinstance(found, ReadFailure) else found


def neighboured(
    home: Snapshot, connecting: Connect, aimed: ProjectId
) -> Snapshot:
    found = parallel.each(
        partial(_neighbours, home, connecting), linked_elsewhere(home, aimed)
    )
    return home.with_each(FrozenList(each for part in found for each in part))


def reusing(
    built: Mapping[ProjectId, Tracker | Refused],
    connecting: Connect | None = None,
) -> Connect:
    def connect_built(home: Snapshot, project: Project) -> Tracker | Refused:
        match built.get(project.key):
            case None if connecting is not None:
                return connecting(home, project)
            case None:
                return Refused(
                    f"the tracker of {project.name} wasn't connected"
                )
            case found:
                return found

    return connect_built


def connecting(host: Host | Refused) -> Connect:
    def connect_project(home: Snapshot, project: Project) -> Tracker | Refused:
        if isinstance(host, Refused):
            return host
        return connected(home, host, project)

    return connect_project
