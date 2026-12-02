from dataclasses import dataclass
from typing import TYPE_CHECKING
lazy from pathlib import Path

lazy from ordered import FrozenList

from home.core.github.access import (
    NO_SERVICE_SELECTED,
    AccessError,
    repository_parse,
)
from home.core.github.access import report as access_summary
from home.core.github.board import (
    FieldCreate,
    FieldPlan,
    FieldUpdate,
    SetUp,
    Sync,
    View,
    board_entry,
    field_plans,
    set_up_report,
    synced,
    types_report,
    wanted_statuses,
)
from home.core.github.number import ADAPTER
from home.core.github.routes import issues_route
from home.core.layout import PROJECTS
from home.core.refusal import Refused
from home.shell import files
from home.shell.credentials import HostCredentials, connect, connect_board
from home.shell.github import board as hosted
from home.shell.github.client import fetch
lazy from home.core.backend.root import Selection
lazy from home.core.project import Project
lazy from home.shell.github.client import Client

if TYPE_CHECKING:
    from home.core.github.mapping.root import Selected, TrackerMapping


@dataclass(frozen=True, slots=True)
class Clients:
    issues: Client
    boards: Client


def _failed(step: str, error: AccessError) -> Refused:
    return Refused(f"{step}: {error}")


def _types_line(
    host: HostCredentials, tracker: TrackerMapping
) -> tuple[str, bool]:
    client = connect(host, tracker.selection)
    types = (
        hosted.issue_types(client)
        if not isinstance(client, AccessError)
        else client
    )
    if isinstance(types, AccessError):
        return f"issue types: {types}\n", True
    return types_report(tracker.flow, types), False


def _tracker_lines(
    host: HostCredentials, name: str, tracker: TrackerMapping
) -> tuple[str, bool]:
    line, refused = hosted.access_line(host, name, tracker.selection)
    if tracker.selection.board is None:
        return line, refused
    types, types_refused = _types_line(host, tracker)
    return line + types, refused or types_refused


def _reach(host: HostCredentials, selection: Selection) -> AccessError | None:
    client = connect(host, selection)
    if isinstance(client, AccessError):
        return client
    reply = fetch(
        client, "GET", issues_route(client.repository), {"per_page": "1"}
    )
    return reply if isinstance(reply, AccessError) else None


def access(selected: Selected, host: HostCredentials) -> tuple[str, int]:
    selection = selected.project.backends.tracker
    if selection is None or selection.adapter != ADAPTER:
        return NO_SERVICE_SELECTED, 0
    result = _reach(host, selection)
    said = access_summary(result)
    if selected.tracker is None:
        return said, int(result is not None)
    lines, refused = _tracker_lines(
        host, selected.project.name, selected.tracker
    )
    return said + lines, int(result is not None or refused)


def _record(root: Path, project: Project, board_id: str) -> Refused | None:
    entries = board_entry(board_id)
    if isinstance(entries, Refused):
        return entries
    refused = files.record(
        root, (PROJECTS, str(project.key), "backends", "tracker"), entries
    )
    return (
        Refused(f"{refused.reason}; the new board {board_id} isn't recorded")
        if refused is not None
        else None
    )


def _create(root: Path, project: Project, clients: Clients) -> str | Refused:
    nodes = hosted.node_ids(clients.issues)
    if isinstance(nodes, AccessError):
        return _failed("repository", nodes)
    made = hosted.create_board(
        clients.boards, nodes.owner, nodes.repository, project.title
    )
    if isinstance(made, AccessError):
        return _failed("creating the board", made)
    refused = _record(root, project, made.id)
    return refused if refused is not None else made.id


def _synced_statuses(
    boards: Client, tracker: TrackerMapping, project: Project, view: View
) -> Sync | Refused:
    status = view.status
    if status is None:
        return Refused(f"board {view.url} has no Status field")
    sync = synced(
        wanted_statuses(tracker.flow.board(project.key)), status.options
    )
    if not sync.changes(status.options):
        return sync
    failed = hosted.set_status_options(boards, status.id, sync.options)
    return _failed("status options", failed) if failed is not None else sync


def _write_field(
    boards: Client, board_id: str, plan: FieldPlan
) -> AccessError | None:
    match plan.write:
        case FieldCreate():
            return hosted.create_field(
                boards, board_id, plan.name, plan.sync.options
            )
        case FieldUpdate(id=field_id):
            return hosted.set_status_options(
                boards, field_id, plan.sync.options
            )
        case _:
            return None


def _sync_fields(
    boards: Client, board_id: str, plans: FrozenList[FieldPlan]
) -> Refused | None:
    for plan in plans:
        failed = _write_field(boards, board_id, plan)
        if failed is not None:
            return _failed("board fields", failed)
    return None


def _add_open_issues(clients: Clients, board_id: str) -> int | Refused:
    open_issues = hosted.open_issues(clients.issues)
    if isinstance(open_issues, AccessError):
        return _failed("open issues", open_issues)
    added = hosted.add_items(clients.boards, board_id, open_issues)
    if isinstance(added, AccessError):
        return _failed("adding open issues", added)
    return len(open_issues)


def _viewed(boards: Client, board_id: str) -> View | Refused:
    view = hosted.board(boards, board_id)
    return _failed("board", view) if isinstance(view, AccessError) else view


def _set_up(
    root: Path, project: Project, tracker: TrackerMapping, clients: Clients
) -> tuple[str, int] | Refused:
    existing = tracker.selection.board
    board_id = (
        existing if existing is not None else _create(root, project, clients)
    )
    if isinstance(board_id, Refused):
        return board_id
    view = _viewed(clients.boards, board_id)
    if isinstance(view, Refused):
        return view
    sync = _synced_statuses(clients.boards, tracker, project, view)
    if isinstance(sync, Refused):
        return sync
    plans = field_plans(tracker.flow, view)
    refused = _sync_fields(clients.boards, board_id, plans)
    if refused is not None:
        return refused
    added = _add_open_issues(clients, board_id)
    if isinstance(added, Refused):
        return added
    created = None if existing is not None else board_id
    return set_up_report(SetUp(created, view, sync, plans, added)), 0


def _clients(
    host: HostCredentials, tracker: TrackerMapping
) -> Clients | Refused:
    repository = repository_parse(tracker.selection.resource)
    if isinstance(repository, AccessError):
        return _failed("tracker", repository)
    issues = connect(host, tracker.selection)
    if isinstance(issues, AccessError):
        return _failed("issues", issues)
    boards = connect_board(host, repository)
    if isinstance(boards, AccessError):
        return _failed("board", boards)
    return Clients(issues, boards)


def board(
    root: Path, selected: Selected, host: HostCredentials
) -> tuple[str, int] | Refused:
    tracker = selected.tracker
    if tracker is None:
        return Refused(f"{selected.project.name} has no GitHub tracker")
    clients = _clients(host, tracker)
    if isinstance(clients, Refused):
        return clients
    return _set_up(root, selected.project, tracker, clients)
