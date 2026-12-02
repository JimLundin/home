lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.backend.root import debug_quoted
from home.core.canvas.root import issue_key
from home.core.flow.eval import Move
from home.core.flow.findings import Finding, Report, of_issue
from home.core.flow.snapshot import named, subject
from home.core.flow.vocabulary import Severity
from home.core.issue.observation import Invalid, Observation
from home.core.refusal import Refused
lazy from home.core.canvas.root import CanvasKey
lazy from home.core.canvas.stray import Held
lazy from home.core.flow.given import Fetched, Listed, Resolved
lazy from home.core.flow.snapshot import Snapshot
lazy from home.core.project import Project


def canvas_named(home: Snapshot, key: CanvasKey) -> str:
    return f"canvas {key.name} of {subject(home, key.project, key.issue)}"


def providers(projects: Sequence[Project]) -> FrozenList[str]:
    profiles = sorted(
        dict.fromkeys(
            profile for project in projects for profile in project.provides
        )
    )
    providing = (
        (
            profile,
            [
                project.name
                for project in projects
                if profile in project.provides
            ],
        )
        for profile in profiles
    )
    return FrozenList(
        f"profile {debug_quoted(profile)} is provided by more than one project: {', '.join(names)}"
        for profile, names in providing
        if len(names) > 1
    )


def _error(subject_text: str | None, message: str) -> Finding:
    return Finding(Severity.ERROR, subject_text, message)


def check(home: Snapshot) -> Report:
    flow = home.flow
    if isinstance(flow, Refused):
        return Report(FrozenList((_error(None, flow.reason),)))
    graph = home.graph
    found = [
        _error(None, problem)
        for problem in (
            *home.listing.problems,
            *home.unread,
            *providers(home.listing.projects),
        )
    ]
    found.extend(
        _error(subject(home, problem.project, problem.record), str(problem))
        for problem in graph.problems
    )
    for issue in graph.issues:
        found.extend(
            of_issue(
                flow,
                graph.issues,
                issue,
                Move(issue, issue),
                subject(home, issue.project, issue.id),
            )
        )
    return Report(FrozenList(found))


def _unheld(fetched: Fetched, resolved: Resolved) -> str | None:
    suffix = ": write the canvas under an issue that exists, or remove it"
    match resolved.get(issue_key(fetched.key)):
        case Observation():
            return None
        case Refused(reason):
            return f"{reason}{suffix}"
        case None:
            return f"{fetched.key.issue} wasn't looked up{suffix}"


def _canvas_wrong(fetched: Fetched, resolved: Resolved) -> str | None:
    match fetched.got:
        case Refused(reason):
            return reason
        case None:
            return "the store lists it but returns nothing"
        case _:
            return _unheld(fetched, resolved)


def canvases(
    home: Snapshot, every: Held[Fetched] | Refused, resolved: Resolved
) -> FrozenList[Finding]:
    if isinstance(every, Refused):
        return FrozenList((_error(None, f"canvases: {every.reason}"),))
    wrong = (
        (fetched, _canvas_wrong(fetched, resolved))
        for fetched in every.canvases
    )
    named_wrong = (
        _error(canvas_named(home, fetched.key), message)
        for fetched, message in wrong
        if message is not None
    )
    strays = (_error(stray.place, str(stray.reason)) for stray in every.strays)
    return FrozenList((*named_wrong, *strays))


def unavailable(trackers: Sequence[str]) -> FrozenList[Finding]:
    return FrozenList(_error(None, reason) for reason in trackers)


def _listing_findings(home: Snapshot, listed_one: Listed) -> list[Finding]:
    match listed_one.listing:
        case Refused(reason):
            return [_error(named(home, listed_one.project), reason)]
        case records:
            return [
                _error(
                    subject(home, listed_one.project, state.record.id),
                    state.record.reason,
                )
                for record in records
                for state in [record.state]
                if isinstance(state, Invalid)
            ]


def listed(home: Snapshot, listings: Sequence[Listed]) -> FrozenList[Finding]:
    return FrozenList(
        finding
        for held in listings
        for finding in _listing_findings(home, held)
    )
