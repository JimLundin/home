from dataclasses import dataclass, field
from typing import override
lazy from collections.abc import Sequence

from ordered import FrozenList

from home.core.backend.root import debug_quoted
from home.core.flow.eval import Failure, Move, holds
from home.core.flow.vocabulary import (
    LiteralBool,
    LiteralText,
    Predicate,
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
    Rule,
    Severity,
)
lazy from home.core.flow.vocabulary import Flow
lazy from home.core.issue.model import Issue


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    subject: str | None
    message: str

    @override
    def __str__(self) -> str:
        word = "error" if self.severity is Severity.ERROR else "warn "
        subject = f"{self.subject}  " if self.subject is not None else ""
        return f"{word}  {subject}{self.message}\n"


@dataclass(frozen=True, slots=True)
class Report:
    findings: FrozenList[Finding] = field(default_factory=FrozenList[Finding])

    def extended(self, more: Sequence[Finding]) -> Report:
        kept = list(self.findings)
        for finding in more:
            if finding not in kept:
                kept.append(finding)
        return Report(FrozenList(kept))

    def failed(self) -> bool:
        return any(
            finding.severity is Severity.ERROR for finding in self.findings
        )

    def text(self) -> str:
        errors = sum(
            finding.severity is Severity.ERROR for finding in self.findings
        )
        warnings = len(self.findings) - errors
        lines = "".join(str(finding) for finding in self.findings)
        return f"{lines}{errors} errors, {warnings} warnings\n"


type _Leaf = (
    PredicateKind
    | PredicateStage
    | PredicateStatusRole
    | PredicateHas
    | PredicateHasSection
)

type _Wrapper = PredicateFrom | PredicateTo | PredicateNot

type _Listing = PredicateAll | PredicateAny


def _word_of(predicate: Predicate) -> str:
    return type(predicate).__name__.removeprefix("Predicate").lower()


def _leaf(predicate: _Leaf) -> str:
    match predicate:
        case PredicateKind(name) | PredicateStage(name) | PredicateHas(name):
            return f"{{ {_word_of(predicate)} = {debug_quoted(name)} }}"
        case PredicateStatusRole(role):
            return f"{{ status_role = {debug_quoted(role.word())} }}"
        case PredicateHasSection(heading):
            return f"{{ has_section = {debug_quoted(heading)} }}"


def _wrapped(predicate: _Wrapper) -> str:
    return f"{{ {_word_of(predicate)} = {describe(predicate.inner)} }}"


def _listed(predicate: _Listing) -> str:
    shown = ", ".join(describe(part) for part in predicate.parts)
    return f"{{ {_word_of(predicate)} = [{shown}] }}"


def _described_field(predicate: PredicateField) -> str:
    match predicate.value:
        case LiteralText(text):
            shown = debug_quoted(text)
        case LiteralBool(flag):
            shown = "true" if flag else "false"
    return f"{{ field = {{ {predicate.name} = {shown} }} }}"


def _described_across(predicate: PredicateAcross) -> str:
    word = predicate.quantifier.value.lower()
    via = debug_quoted(predicate.via)
    condition = describe(predicate.condition)
    return f"{{ {word} = {{ via = {via}, where = {condition} }} }}"


def describe(predicate: Predicate) -> str:
    match predicate:
        case PredicateAll() | PredicateAny():
            return _listed(predicate)
        case PredicateFrom() | PredicateTo() | PredicateNot():
            return _wrapped(predicate)
        case PredicateField():
            return _described_field(predicate)
        case PredicateAcross():
            return _described_across(predicate)
        case _:
            return _leaf(predicate)


def explain(failure: Failure) -> str:
    via = ", ".join(f"{step.via} {step.issue}" for step in failure.path)
    path = f" (via {via})" if failure.path else ""
    return f"{describe(failure.predicate)} fails on {failure.issue}{path}"


def broken(
    flow: Flow, issues: FrozenList[Issue], issue: Issue, moving: Move
) -> FrozenList[tuple[Rule, Failure]]:
    return FrozenList(
        (rule, failure)
        for rule in flow.rules
        if holds(flow, issues, issue, moving, rule.when) is None
        for failure in [holds(flow, issues, issue, moving, rule.require)]
        if failure is not None
    )


def of_issue(
    flow: Flow,
    issues: FrozenList[Issue],
    issue: Issue,
    moving: Move,
    subject: str,
) -> FrozenList[Finding]:
    kind = flow.kind(issue.kind)
    expected = kind.sections if kind is not None else FrozenList[str]()
    lacking = (
        Finding(
            Severity.WARN, subject, f"lacks the section {debug_quoted(section)}"
        )
        for section in expected
        if holds(flow, issues, issue, moving, PredicateHasSection(section))
        is not None
    )
    failed = (
        Finding(rule.severity, subject, f"{rule.message}: {explain(failure)}")
        for rule, failure in broken(flow, issues, issue, moving)
    )
    return FrozenList((*lacking, *failed))
