import sys
import webbrowser
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from ordered import FrozenList, FrozenOrderedSet

from home.core import lane, repos
from home.core.backend.root import access_requested
from home.core.canvas.root import Canvas, CanvasFile, CanvasKey
from home.core.canvas.stray import Held
from home.core.flow.command import (
    AskedFlow,
    AskedLocal,
    Command,
    CommandCanvasPut,
    CommandCanvasSchema,
    CommandCanvasShow,
    CommandUsage,
    CommandWrong,
    Local,
    asked,
    needs,
    neighbourhood_of,
    project_of,
)
from home.core.flow.command import issue as issue_of
from home.core.flow.given import (
    Checked,
    Fetched,
    Given,
    GivenCanvases,
    GivenCheck,
    GivenMilestones,
    GivenText,
    Listed,
    NeedCanvases,
    NeedCheck,
    NeedMilestones,
    NeedRead,
    Source,
    SourceFile,
    SourceStdin,
    Wanted,
)
from home.core.flow.run import Outcome, Work, refusal, run
from home.core.flow.snapshot import named, subject
from home.core.github.mapping.root import selected
from home.core.issue.tracking import ReadFailure
from home.core.lane import base_requested, lane_selection
from home.core.milestone import root as milestone
from home.core.milestone.root import AskedList, Record
from home.core.refusal import Refused
from home.shell import checkouts, files, milestones, parallel
from home.shell.github import canvases, issues, merge_queue, setup, work, write
from home.shell.github import milestones as hosted
from home.shell.github.tracker import around, cataloged, neighboured, reusing
from home.shell.github.write import Unfinished
lazy from home.core.github.canvas import Found
lazy from home.core.ids import ProjectId
lazy from home.core.issue.observation import Observation
lazy from home.shell.github.issues import Tracker

if TYPE_CHECKING:
    from home.core.flow.change import CanvasWrite, Change, Context
    from home.core.flow.snapshot import Snapshot
    from home.core.issue_ids import IssueId, IssueKey
    from home.shell.github.client import Host
    from home.shell.github.tracker import Connect

USAGE_EXIT = 2

FAILED = 1


@dataclass(frozen=True, slots=True)
class Environment:
    user: str | None
    host: Host | Refused
    context: Context
    connect: Connect
    root: Path | None = None


def _refused(refused: Refused) -> tuple[str, int]:
    return refusal(refused.reason), FAILED


def _access(
    home: Snapshot, name: str, environment: Environment
) -> tuple[str, int]:
    hosted = environment.host
    if isinstance(hosted, Refused):
        return _refused(hosted)
    chosen = selected(home, name)
    if isinstance(chosen, Refused):
        return _refused(chosen)
    return setup.access(chosen, hosted)


def _base(
    home: Snapshot, project: str, environment: Environment
) -> tuple[str, int]:
    hosted = environment.host
    if isinstance(hosted, Refused):
        return _refused(hosted)
    selection = lane_selection(home, project)
    if isinstance(selection, Refused):
        return _refused(selection)
    return lane.answered(merge_queue.queued(hosted, selection))


def _milestone(
    home: Snapshot,
    asked_milestone: milestone.Asked | Refused,
    environment: Environment,
) -> tuple[str, int]:
    match asked_milestone:
        case Refused(reason):
            return f"usage: {reason}\n", USAGE_EXIT
        case AskedList(project=name):
            aimed = home.project(name)
            held, _, built = cataloged(
                home,
                environment.connect,
                aimed.key if aimed is not None else None,
            )
            return milestones.answered(
                held, asked_milestone, reusing(built, environment.connect)
            )
        case _:
            return milestones.answered(
                home, asked_milestone, environment.connect
            )


def _tracker(
    home: Snapshot, environment: Environment, project: ProjectId
) -> Tracker | Refused:
    known = home.project(str(project))
    if known is None:
        return Refused(f"unknown project {project}")
    return environment.connect(home, known)


def _read(
    home: Snapshot, environment: Environment, key: IssueKey
) -> Observation | Refused:
    tracker = _tracker(home, environment, key.project)
    if isinstance(tracker, Refused):
        return tracker
    read = issues.read(tracker, key.id)
    if isinstance(read, ReadFailure):
        return Refused(f"the tracker of {named(home, key.project)}: {read}")
    return read


def _found(
    home: Snapshot, command: Command, environment: Environment
) -> Observation | Refused | None:
    key = issue_of(command)
    if key is None:
        return None
    match command:
        case CommandCanvasPut() | CommandCanvasShow():
            held = home.observation(key.project, key.id)
            return (
                held
                if held is not None
                else Refused(f"no issue {key.id} in {named(home, key.project)}")
            )
        case _:
            return _read(home, environment, key)


def _stdin() -> str | Refused:
    if sys.stdin.isatty():
        return Refused(
            "stdin is a terminal: give the text, --file <path>, or pipe it in"
        )
    try:
        return sys.stdin.buffer.read().decode("utf-8")
    except OSError as error:
        return Refused(f"stdin: {files.os_failure(error)}")
    except UnicodeDecodeError:
        return Refused("stdin: stream did not contain valid UTF-8")


def _text(source: Source) -> str | Refused:
    match source:
        case SourceFile(path):
            read = files.text(Path(path))
            return (
                Refused(f"{path}: {read.reason}")
                if isinstance(read, Refused)
                else read
            )
        case SourceStdin():
            return _stdin()


def _fetch(project: ProjectId, found: Found) -> Fetched:
    canvas = found.canvas
    got = (
        CanvasFile(found.updated, found.by, canvas)
        if isinstance(canvas, Canvas)
        else Refused(str(canvas))
    )
    return Fetched(CanvasKey(project, found.issue, found.name), got)


def _fetched(
    home: Snapshot, environment: Environment, wanted: Wanted
) -> Held[Fetched] | Refused:
    tracker = _tracker(home, environment, wanted.project)
    if isinstance(tracker, Refused):
        return tracker
    found = canvases.found(tracker.issues, wanted.issue)
    if isinstance(found, Refused):
        return found
    named_only = wanted.name is not None
    return Held(
        FrozenList(
            _fetch(wanted.project, each)
            for each in found.canvases
            if not named_only or each.name == wanted.name
        ),
        found.strays if not named_only else FrozenList(),
    )


def _milestones_of(tracker: Tracker | Refused) -> FrozenList[Record] | Refused:
    if isinstance(tracker, Refused):
        return tracker
    return hosted.listed(tracker.issues)


def _listed_ids(listed: Listed) -> FrozenOrderedSet[IssueId] | None:
    if isinstance(listed.listing, Refused):
        return None
    return FrozenOrderedSet(record.id() for record in listed.listing)


def _merged(
    held: Held[Fetched], project: ProjectId, more: Held[Found]
) -> Held[Fetched]:
    return Held(
        held.canvases
        + FrozenList(_fetch(project, found) for found in more.canvases),
        held.strays + more.strays,
    )


def _project_canvases(
    home: Snapshot, environment: Environment, listed: Listed
) -> tuple[ProjectId, Held[Found] | Refused] | None:
    tracker = _tracker(home, environment, listed.project)
    listed_ids = _listed_ids(listed)
    if isinstance(tracker, Refused) or listed_ids is None:
        return None
    return listed.project, canvases.every(tracker.issues, listed_ids)


def _checked(
    home: Snapshot, environment: Environment, listings: FrozenList[Listed]
) -> Checked:
    read = parallel.each(
        partial(_project_canvases, home, environment), listings
    )
    found = FrozenList(each for each in read if each is not None)
    fetched: Held[Fetched] = Held()
    for project, every in found:
        if not isinstance(every, Refused):
            fetched = _merged(fetched, project, every)
    unavailable = FrozenList(
        every.reason for _, every in found if isinstance(every, Refused)
    )
    return Checked(fetched, unavailable, listings)


def _given(
    home: Snapshot,
    command: Command,
    environment: Environment,
    listings: FrozenList[Listed],
) -> Given | None:
    match needs(command):
        case NeedRead(source):
            return GivenText(_text(source))
        case NeedCanvases(wanted):
            return GivenCanvases(_fetched(home, environment, wanted))
        case NeedCheck():
            return GivenCheck(_checked(home, environment, listings))
        case NeedMilestones(project):
            return GivenMilestones(
                _milestones_of(_tracker(home, environment, project))
            )
        case None:
            return None


def _unlisted(
    listings: FrozenList[Listed], aimed: ProjectId | None
) -> Refused | None:
    outcomes = (item.listing for item in listings if item.project == aimed)
    return next((one for one in outcomes if isinstance(one, Refused)), None)


def _written(
    home: Snapshot, environment: Environment, change: Change
) -> IssueId | Refused:
    tracker = _tracker(home, environment, change.observation.project())
    if isinstance(tracker, Refused):
        return tracker
    written = write.write(tracker, change)
    if isinstance(written, Unfinished):
        return _unfinished(home, change, written)
    return written


def _put(
    home: Snapshot, environment: Environment, put: CanvasWrite
) -> Refused | None:
    tracker = _tracker(home, environment, put.key.project)
    if isinstance(tracker, Refused):
        return tracker
    return canvases.put(tracker.issues, put.key, put.file)


def _unfinished(home: Snapshot, change: Change, written: Unfinished) -> Refused:
    opened = subject(home, change.observation.project(), written.opened)
    return Refused(f"opened {opened}, then {written.refused.reason}")


def _worked(
    home: Snapshot, environment: Environment, started: Work | None
) -> Refused | None:
    if started is None:
        return None
    key = started.issue
    tracker = _tracker(home, environment, key.project)
    if isinstance(tracker, Refused):
        return tracker
    held = home.observation(key.project, key.id)
    locator = held.locator if held is not None else None
    node = locator.addresses.get("node_id") if locator is not None else None
    if started.branch is not None and node is not None:
        linked = work.link_branch(tracker.issues, node, started.branch)
        if linked is not None:
            return linked
    return work.assign(tracker.issues, key.id, started.assignees)


def _checkout(
    home: Snapshot, root: Path | None, project: ProjectId
) -> Path | None:
    if root is None:
        return None
    found = repos.placed(home.listing.projects, checkouts.found(root))
    first = next(
        (
            path
            for each in found
            if each.name == named(home, project)
            for path in each.checkouts
        ),
        None,
    )
    return root / first if first is not None else None


def _branch_said(branch: str, at: Path | None) -> str:
    hint = f"git fetch && git switch {branch}\n"
    failure = checkouts.switch(at, branch) if at is not None else None
    match (at, failure):
        case (None, _):
            return f"branch {branch}\n{hint}"
        case (_, str() as why):
            return (
                f"branch {branch}\nhome: could not switch to it: {why}\n{hint}"
            )
        case _:
            return f"branch {branch}, checked out\n"


def _switched(
    home: Snapshot, environment: Environment, started: Work | None
) -> str:
    match started:
        case Work(issue, str() as branch):
            at = _checkout(home, environment.root, issue.project)
            return _branch_said(branch, at)
        case _:
            return ""


def _kept(
    home: Snapshot, environment: Environment, outcome: Outcome
) -> tuple[str, int]:
    worked = _worked(home, environment, outcome.work)
    if worked is not None:
        return outcome.ended(worked)
    made: list[IssueId] = []
    for change in outcome.changes:
        written = _written(home, environment, change)
        if isinstance(written, Refused):
            return outcome.ended(written)
        made.append(written)
    for put in outcome.canvases:
        refused = _put(home, environment, put)
        if refused is not None:
            return outcome.ended(refused)
    text, code = outcome.named(home, made).ended(None)
    return text + _switched(home, environment, outcome.work), code


def _flow(
    home: Snapshot, command: Command, environment: Environment
) -> tuple[str, int]:
    context = environment.context
    if isinstance(command, CommandUsage | CommandWrong | CommandCanvasSchema):
        return run(command, None, None, home, context).ended(None)
    aimed = project_of(command)
    near = neighbourhood_of(command)
    listed, listings, built = (
        around(home, environment.connect, near)
        if near is not None
        else cataloged(home, environment.connect, aimed)
    )
    unlisted = _unlisted(listings, aimed)
    if unlisted is not None:
        return _refused(unlisted)
    reused = replace(environment, connect=reusing(built, environment.connect))
    held = (
        neighboured(listed, reused.connect, aimed)
        if aimed is not None
        else listed
    )
    outcome = run(
        command,
        _given(held, command, reused, listings),
        _found(held, command, reused),
        held,
        context,
    )
    if outcome.web is not None:
        _ = webbrowser.open(outcome.web)
    return _kept(held, reused, outcome)


def answered(
    home: Snapshot, arguments: FrozenList[str], environment: Environment
) -> tuple[str, int] | Local:
    access = access_requested(arguments)
    if access is not None:
        return _access(home, access, environment)
    lane_project = base_requested(arguments)
    if lane_project is not None:
        return _base(home, lane_project, environment)
    asked_milestone = milestone.asked(arguments)
    if asked_milestone is not None:
        return _milestone(home, asked_milestone, environment)
    match asked(arguments, home):
        case AskedLocal(local):
            return local
        case AskedFlow(command):
            return _flow(home, command, environment)
