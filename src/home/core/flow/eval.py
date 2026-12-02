from dataclasses import dataclass

from ordered import FrozenList

from home.core.flow.root import STAGE_KEY
from home.core.flow.vocabulary import (
    LiteralBool,
    LiteralText,
    PredicateAcross,
    PredicateAll,
    PredicateAny,
    PredicateField,
    PredicateFrom,
    PredicateHas,
    PredicateHasSection,
    PredicateKind,
    PredicateNot,
    PredicateStage,
    PredicateStatusRole,
    PredicateTo,
    Quantifier,
)
from home.core.issue.model import Bool, Text, Texts
lazy from home.core.flow.vocabulary import Flow, Literal, Predicate
lazy from home.core.issue.model import Issue
lazy from home.core.issue_ids import IssueId, IssueKey


@dataclass(frozen=True, slots=True)
class Move:
    from_: Issue | None = None
    to: Issue | None = None


@dataclass(frozen=True, slots=True)
class Step:
    via: str
    issue: IssueId


@dataclass(frozen=True, slots=True)
class Failure:
    predicate: Predicate
    issue: IssueId
    path: FrozenList[Step]


def _failure(
    predicate: Predicate, issue: Issue, path: FrozenList[Step]
) -> Failure:
    return Failure(predicate, issue.id, path)


def _any_of(
    outcomes: FrozenList[Failure | None], otherwise: Failure
) -> Failure | None:
    if any(outcome is None for outcome in outcomes):
        return None
    return next(iter(outcomes), otherwise)


def _presence(issue: Issue, atom: Predicate) -> bool:
    match atom:
        case PredicateHas(name):
            return (
                (name == STAGE_KEY and issue.stage is not None)
                or name in issue.fields
                or bool(issue.links.get(name))
            )
        case PredicateHasSection(heading):
            return any(had.heading == heading for had in issue.sections)
        case _:
            return False


@dataclass(frozen=True, slots=True)
class _Walk:
    flow: Flow
    issues: FrozenList[Issue]
    moving: Move

    def holds(
        self, issue: Issue, predicate: Predicate, path: FrozenList[Step]
    ) -> Failure | None:
        match predicate:
            case PredicateAll(parts):
                return next(
                    (
                        failure
                        for part in parts
                        if (failure := self.holds(issue, part, path))
                        is not None
                    ),
                    None,
                )
            case PredicateAny(parts):
                return _any_of(
                    FrozenList(self.holds(issue, part, path) for part in parts),
                    _failure(predicate, issue, path),
                )
            case PredicateNot(inner):
                return self._negated(issue, predicate, inner, path)
            case PredicateFrom(inner) | PredicateTo(inner):
                return self._moved(issue, predicate, inner, path)
            case PredicateAcross():
                return self._across(issue, predicate, path)
            case _:
                return self._atomic(issue, predicate, path)

    def _negated(
        self,
        issue: Issue,
        predicate: Predicate,
        inner: Predicate,
        path: FrozenList[Step],
    ) -> Failure | None:
        if self.holds(issue, inner, path) is None:
            return _failure(predicate, issue, path)
        return None

    def _atomic(
        self, issue: Issue, atom: Predicate, path: FrozenList[Step]
    ) -> Failure | None:
        if self._atom(issue, atom):
            return None
        return _failure(atom, issue, path)

    def _moved(
        self,
        issue: Issue,
        predicate: Predicate,
        inner: Predicate,
        path: FrozenList[Step],
    ) -> Failure | None:
        side = (
            self.moving.from_
            if isinstance(predicate, PredicateFrom)
            else self.moving.to
        )
        if side is None:
            return _failure(predicate, issue, path)
        return self.holds(side, inner, path)

    def _across(
        self, issue: Issue, predicate: PredicateAcross, path: FrozenList[Step]
    ) -> Failure | None:
        reached = self._reached(issue, predicate.via)

        def longer(target: Issue) -> FrozenList[Step]:
            return FrozenList((*path, Step(predicate.via, target.id)))

        def outcome(target: Issue) -> Failure | None:
            return self.holds(target, predicate.condition, longer(target))

        match predicate.quantifier:
            case Quantifier.ALL:
                return next(
                    (
                        failure
                        for target in reached
                        if (failure := outcome(target)) is not None
                    ),
                    None,
                )
            case Quantifier.ANY:
                return _any_of(
                    FrozenList(outcome(target) for target in reached),
                    _failure(predicate, issue, path),
                )
            case Quantifier.NONE:
                return next(
                    (
                        Failure(
                            PredicateNot(predicate.condition),
                            target.id,
                            longer(target),
                        )
                        for target in reached
                        if outcome(target) is None
                    ),
                    None,
                )

    def _reached(self, issue: Issue, via: str) -> FrozenList[Issue]:
        found = self.flow.relation(via)
        if found is None:
            return FrozenList()
        relation, reverse = found
        if reverse:
            return FrozenList(
                other
                for other in self.issues
                if any(
                    target.project == issue.project and target.id == issue.id
                    for target in other.links.get(relation.name, ())
                )
            )
        return FrozenList(
            other
            for target in issue.links.get(relation.name, ())
            for other in [self._issue_at(target)]
            if other is not None
        )

    def _issue_at(self, target: IssueKey) -> Issue | None:
        return next(
            (
                other
                for other in self.issues
                if other.project == target.project and other.id == target.id
            ),
            None,
        )

    def _atom(self, issue: Issue, atom: Predicate) -> bool:
        match atom:
            case PredicateKind(kind):
                return issue.kind == kind
            case PredicateStage(stage):
                return issue.stage == stage
            case PredicateStatusRole(role):
                return self.flow.role(issue) == role
            case PredicateField(name, value):
                return self._field(issue, name, value)
            case _:
                return _presence(issue, atom)

    def _field(self, issue: Issue, name: str, value: Literal) -> bool:
        declared = self.flow.field(issue.kind, name)
        given = issue.fields.get(
            name, declared.default if declared is not None else None
        )
        match (given, value):
            case (Text(text), LiteralText(wanted)):
                return text == wanted
            case (Texts(texts), LiteralText(wanted)):
                return wanted in texts
            case (Bool(flag), LiteralBool(wanted)):
                return flag == wanted
            case _:
                return False


def holds(
    flow: Flow,
    issues: FrozenList[Issue],
    issue: Issue,
    moving: Move,
    predicate: Predicate,
) -> Failure | None:
    return _Walk(flow, issues, moving).holds(issue, predicate, FrozenList())
