from base64 import b16encode
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import groupby
from typing import override
from unicodedata import category
lazy from collections.abc import Mapping

from ordered import FrozenList, FrozenOrderedSet

from home.core.backend.root import ESCAPES, UNPRINTABLE
from home.core.flow.root import STAGE_KEY, admitted
from home.core.issue.model import ARROW, Issue
from home.core.issue_ids import IssueKey, said_from
lazy from home.core.flow.vocabulary import Flow
lazy from home.core.ids import ProjectId
lazy from home.core.issue.model import Datum
lazy from home.core.issue_ids import IssueId

ID = "id"

KIND = "kind"

STATUS = "status"

BRANCH_PREFIX = "issue/"

REF_NAME_PUNCTUATION = "-_"


@dataclass(frozen=True, slots=True)
class Problem:
    project: ProjectId
    record: str
    field: str | None
    message: str

    @override
    def __str__(self) -> str:
        if self.field is not None:
            return f"{self.field}: {self.message}"
        return self.message


@dataclass(frozen=True, slots=True)
class Graph:
    issues: FrozenList[Issue] = field(default_factory=FrozenList[Issue])
    problems: FrozenList[Problem] = field(default_factory=FrozenList[Problem])


type Record = Issue | Problem


def _escaped(character: str) -> str:
    named = ESCAPES.get(character)
    if named is not None:
        return named
    if character != " " and category(character) in UNPRINTABLE:
        return f"\\u{{{ord(character):x}}}"
    return character


def _debug(text: str) -> str:
    return '"' + "".join(_escaped(character) for character in text) + '"'


def _fail(issue: Issue, name: str, message: str) -> Problem:
    return Problem(issue.project, str(issue.id), name, message)


def _not_declared(issue: Issue, name: str) -> Problem:
    return _fail(
        issue, name, f"is not a field or relation of {_debug(issue.kind)}"
    )


def _field_problem(
    flow: Flow, issue: Issue, name: str, datum: Datum
) -> Problem | None:
    declared = flow.field(issue.kind, name)
    if declared is None:
        return _not_declared(issue, name)
    refused = admitted(declared.value, datum)
    return _fail(issue, name, refused.reason) if refused is not None else None


def _link_problem(
    flow: Flow, issue: Issue, name: str, targets: FrozenList[IssueKey]
) -> Problem | None:
    relation = next(
        (
            relation
            for relation in flow.relations
            if relation.name == name and relation.starts_from(issue.kind)
        ),
        None,
    )
    if relation is None:
        return _not_declared(issue, name)
    if not relation.many and len(targets) != 1:
        return _fail(issue, name, "points to one issue, not a list")
    return None


def _declaration_problem(flow: Flow, issue: Issue) -> Problem | None:
    if flow.kind(issue.kind) is None:
        return _fail(issue, KIND, f"no kind is called {_debug(issue.kind)}")
    if flow.status(issue.project, issue.status) is None:
        return _fail(
            issue, STATUS, f"no status is called {_debug(issue.status)}"
        )
    if issue.stage is not None and flow.stage(issue.stage) is None:
        return _fail(
            issue, STAGE_KEY, f"no stage is called {_debug(issue.stage)}"
        )
    return None


def validate(flow: Flow, issue: Issue) -> Problem | None:
    declared = _declaration_problem(flow, issue)
    if declared is not None:
        return declared
    problems = (
        *(
            _field_problem(flow, issue, name, datum)
            for name, datum in issue.fields.items()
        ),
        *(
            _link_problem(flow, issue, name, targets)
            for name, targets in issue.links.items()
        ),
    )
    return next((found for found in problems if found is not None), None)


def branch_of(identity: IssueId, declared: str | None) -> str:
    if declared is not None:
        return declared
    text = str(identity)
    if text.isascii() and all(
        character.isalnum() or character in REF_NAME_PUNCTUATION
        for character in text
    ):
        return f"{BRANCH_PREFIX}{text}"
    digest = sha256(text.encode()).digest()
    return f"{BRANCH_PREFIX}{b16encode(digest).decode().lower()}"


def _shared(issues_sorted_by_id: FrozenList[Issue]) -> FrozenList[Problem]:
    sharing = FrozenList(
        FrozenList(group)
        for _, group in groupby(
            issues_sorted_by_id,
            key=lambda issue: IssueKey(issue.project, issue.id),
        )
    )
    return FrozenList(
        Problem(
            issue.project,
            str(issue.id),
            ID,
            f"is also the id of {other.project} {other.id}",
        )
        for group in sharing
        for at, issue in enumerate(group)
        for other_at, other in enumerate(group)
        if at != other_at
    )


@dataclass(frozen=True, slots=True)
class _Held:
    by_id: Mapping[IssueKey, Issue]
    partial: FrozenList[ProjectId]
    unread: FrozenOrderedSet[tuple[ProjectId, str]]


def _reference_message(
    flow: Flow, issue: Issue, name: str, target: IssueKey, context: _Held
) -> str | None:
    said = said_from(target, issue.project)
    match context.by_id.get(target):
        case None:
            return _missing(said, target, context)
        case reached:
            return _unreachable(flow, name, said, reached)


def _missing(said: str, target: IssueKey, context: _Held) -> str | None:
    if (
        target.project in context.partial
        or (target.project, str(target.id)) in context.unread
    ):
        return None
    return f"{said} is no issue"


def _unreachable(
    flow: Flow, name: str, said: str, reached: Issue
) -> str | None:
    relation = next(
        (relation for relation in flow.relations if relation.name == name), None
    )
    if relation is not None and not relation.reaches(reached.kind):
        return f"{said} is a {reached.kind}, which {name} can't point to"
    return None


def _references(
    flow: Flow,
    issues: FrozenList[Issue],
    unread: FrozenOrderedSet[tuple[ProjectId, str]],
    partial: FrozenList[ProjectId],
) -> FrozenList[Problem]:
    context = _Held(
        {IssueKey(issue.project, issue.id): issue for issue in issues},
        partial,
        unread,
    )
    messaged = (
        (issue, name, _reference_message(flow, issue, name, target, context))
        for issue in issues
        for name, targets in issue.links.items()
        for target in targets
    )
    return FrozenList(
        _fail(issue, name, message)
        for issue, name, message in messaged
        if message is not None
    )


@dataclass(frozen=True, slots=True)
class _Visit:
    cycle: FrozenList[IssueKey] | None
    done: FrozenOrderedSet[IssueKey]


def _walk(
    edges: Mapping[IssueKey, FrozenList[IssueKey]],
    at: IssueKey,
    path: FrozenList[IssueKey],
    done: FrozenOrderedSet[IssueKey],
) -> _Visit:
    if at in path:
        return _Visit(FrozenList((*path[path.index(at) :], at)), done)
    return _Visit(None, done) if at in done else _descend(edges, at, path, done)


def _descend(
    edges: Mapping[IssueKey, FrozenList[IssueKey]],
    at: IssueKey,
    path: FrozenList[IssueKey],
    done: FrozenOrderedSet[IssueKey],
) -> _Visit:
    visit = _Visit(None, FrozenOrderedSet((*done, at)))
    for following in edges.get(at, ()):
        visit = _walk(edges, following, FrozenList((*path, at)), visit.done)
        if visit.cycle is not None:
            return visit
    return visit


def _cycle_problems(
    relation: str, cycle: FrozenList[IssueKey]
) -> FrozenList[Problem]:
    message = "is part of a cycle: " + f" {ARROW} ".join(
        str(member.id) for member in cycle
    )
    return FrozenList(
        Problem(member.project, str(member.id), relation, message)
        for member in cycle[1:]
    )


def _relation_cycles(
    relation: str, issues: FrozenList[Issue]
) -> FrozenList[Problem]:
    edges = {
        IssueKey(issue.project, issue.id): targets
        for issue in issues
        for name, targets in issue.links.items()
        if name == relation
    }
    problems: FrozenList[Problem] = FrozenList()
    done: FrozenOrderedSet[IssueKey] = FrozenOrderedSet()
    for issue in issues:
        visit = _walk(
            edges, IssueKey(issue.project, issue.id), FrozenList(), done
        )
        done = visit.done
        if visit.cycle is not None:
            problems += _cycle_problems(relation, visit.cycle)
    return problems


def _cycles(flow: Flow, issues: FrozenList[Issue]) -> FrozenList[Problem]:
    return FrozenList(
        problem
        for relation in flow.relations
        if not relation.cycles
        for problem in _relation_cycles(relation.name, issues)
    )


def _checked(flow: Flow, record: Record) -> Record:
    match record:
        case Problem():
            return record
        case Issue():
            problem = validate(flow, record)
            return problem if problem is not None else record


def _created_order(issue: Issue) -> tuple[bool, int, IssueId]:
    created = issue.created
    return (
        created is None,
        created.value if created is not None else 0,
        issue.id,
    )


def observed(
    flow: Flow, records: FrozenList[Record], partial: FrozenList[ProjectId]
) -> Graph:
    checked = FrozenList(_checked(flow, record) for record in records)
    unread = FrozenOrderedSet(
        (problem.project, problem.record)
        for problem in checked
        if isinstance(problem, Problem)
    )
    issues = FrozenList(
        sorted(
            (issue for issue in checked if isinstance(issue, Issue)),
            key=lambda issue: (issue.project, issue.id),
        )
    )
    problems = FrozenList(
        problem for problem in checked if isinstance(problem, Problem)
    )
    return Graph(
        FrozenList(sorted(issues, key=_created_order)),
        problems
        + _shared(issues)
        + _references(flow, issues, unread, partial)
        + _cycles(flow, issues),
    )


def read(flow: Flow, records: FrozenList[Record]) -> Graph:
    return observed(flow, records, FrozenList())
