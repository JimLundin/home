from typing import TYPE_CHECKING
lazy from collections.abc import Callable, Mapping

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.given import Listed
from home.core.flow.snapshot import Snapshot, named
from home.core.github.access import AccessError, read_failure, repositories_of
from home.core.github.mapping.read import Reading
from home.core.github.mapping.root import TrackerMapping, selected
from home.core.issue.tracking import ReadFailure
from home.core.refusal import Refused
from home.core.tracker import Unread
from home.shell.credentials import HostCredentials, connect, connect_board
from home.shell.github import issues
from home.shell.github.issues import Tracker
lazy from home.core.ids import ProjectId
lazy from home.core.issue.observation import Observation
lazy from home.core.project import Project

if TYPE_CHECKING:
    type Connect = Callable[[Snapshot, Project], Tracker | Refused]


def _refused(name: str, reason: object) -> Refused:
    return Refused(f"the tracker of {name}: {reason}")


def _access(name: str, error: AccessError) -> Refused:
    return _refused(name, read_failure(error))


def _built(
    home: Snapshot,
    host: HostCredentials,
    project: Project,
    mapped: TrackerMapping,
) -> Tracker | Refused:
    board = mapped.selection.board
    if board is None:
        return _refused(
            project.name,
            f"it has no board; `home project board {project.name}` makes one",
        )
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
    return Tracker(client, boards, board, reading, host.endpoint)


def connected(
    home: Snapshot, host: HostCredentials, project: Project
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


def cataloged(
    home: Snapshot, connecting: Connect
) -> tuple[
    Snapshot,
    FrozenList[Listed],
    FrozenOrderedDict[ProjectId, Tracker | Refused],
]:
    held = home
    listed: list[Listed] = []
    built: list[tuple[ProjectId, Tracker | Refused]] = []
    for project in home.listing.projects:
        if project.key in home.ids.tracked:
            tracker = connecting(home, project)
            found = _listing(project, tracker)
            held = held.cataloged(project.key, found)
            listed.append(Listed(project.key, found))
            built.append((project.key, tracker))
    return held, FrozenList(listed), FrozenOrderedDict(built)


def reusing(built: Mapping[ProjectId, Tracker | Refused]) -> Connect:
    def connect_built(_home: Snapshot, project: Project) -> Tracker | Refused:
        match built.get(project.key):
            case None:
                return Refused(
                    f"the tracker of {project.name} wasn't connected"
                )
            case found:
                return found

    return connect_built


def connecting(host: HostCredentials | Refused) -> Connect:
    def connect_project(home: Snapshot, project: Project) -> Tracker | Refused:
        if isinstance(host, Refused):
            return host
        return connected(home, host, project)

    return connect_project
