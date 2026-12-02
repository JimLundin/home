from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.eval import Failure, Move, Step
from home.core.flow.findings import (
    Finding,
    Report,
    broken,
    describe,
    explain,
    of_issue,
)
from home.core.flow.root import load
from home.core.flow.vocabulary import (
    Flow,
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
    Role,
    Severity,
)
from home.core.ids import ProjectId
from home.core.issue.model import Issue, Section, Text
from home.core.issue_ids import IssueId, IssueKey

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7r5n23")

SPEC = "0tm7zt00"

REVIEW = "0tm7zx0c"

SUBJECT = "conductor"


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def linked(
    relation: str, target: str
) -> FrozenOrderedDict[str, FrozenList[IssueKey]]:
    return FrozenOrderedDict([
        (relation, FrozenList([IssueKey(PROJECT, IssueId(target))]))
    ])


def issue(
    name: str, kind: str, status: str, headings: FrozenList[str]
) -> Issue:
    return Issue(
        IssueId(name),
        PROJECT,
        None,
        name,
        kind,
        status,
        None,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "",
        FrozenList(Section(heading, "") for heading in headings),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
        FrozenList(),
    )


def spec() -> Issue:
    return issue(
        SPEC,
        "spec",
        "done",
        FrozenList(("Problem", "Intended design", "Acceptance")),
    )


def review(status: str) -> Issue:
    return replace(
        issue(REVIEW, "review", status, FrozenList(("Scope", "Findings"))),
        fields=FrozenOrderedDict([("focus", Text("design"))]),
        links=linked("parent", SPEC),
    )


def findings_of(
    declared: Flow, issues: FrozenList[Issue], target: Issue
) -> FrozenList[Finding]:
    return of_issue(
        declared, issues, target, Move(target, target), f"{SUBJECT} {target.id}"
    )


def test_a_broken_rule_reports_at_its_severity_with_its_explanation() -> None:
    declared = flow()
    issues = FrozenList((spec(), review("active")))
    assert findings_of(declared, issues, spec()) == FrozenList((
        Finding(
            Severity.WARN,
            f"{SUBJECT} {SPEC}",
            'A spec is done only after a design review: { status_role = "terminal" } fails on 0tm7zx0c (via children 0tm7zx0c)',
        ),
    ))
    assert findings_of(declared, issues, review("active")) == FrozenList((
        Finding(
            Severity.WARN, f"{SUBJECT} {REVIEW}", 'lacks the section "Verdict"'
        ),
    ))


def test_a_strict_rule_fails_the_report_until_the_review_is_done() -> None:
    declared = flow()
    strict = replace(
        declared,
        rules=FrozenList(
            replace(rule, severity=Severity.ERROR) for rule in declared.rules
        ),
    )
    active = FrozenList((spec(), review("active")))
    finished = FrozenList((spec(), review("done")))
    assert Report().extended(findings_of(strict, active, spec())).failed()
    assert not Report().extended(findings_of(strict, finished, spec())).failed()


def test_the_text_lists_each_finding_and_the_counts() -> None:
    declared = flow()
    done = review("done")
    report = Report().extended(
        findings_of(declared, FrozenList((spec(), done)), done)
    )
    assert report.text() == (
        'warn   conductor 0tm7zx0c  lacks the section "Verdict"\n'
        "0 errors, 1 warnings\n"
    )
    assert not report.failed()


def test_the_text_of_an_empty_report_is_only_the_counts() -> None:
    assert Report().text() == "0 errors, 0 warnings\n"


def test_an_error_finding_without_a_subject_prints_bare() -> None:
    report = Report().extended([Finding(Severity.ERROR, None, "broken")])
    assert report.text() == "error  broken\n1 errors, 0 warnings\n"
    assert report.failed()


def test_extending_a_report_skips_findings_it_already_holds() -> None:
    finding = Finding(Severity.WARN, None, "same")
    report = Report().extended([finding, finding]).extended([finding])
    assert report.findings == FrozenList((finding,))


def test_an_active_issue_whose_blocker_isn_t_built_warns() -> None:
    declared = flow()
    blocker = issue(
        "0tm7zz00", "task", "open", FrozenList(("What", "Acceptance"))
    )
    task = replace(
        issue("0tm7zy00", "task", "active", FrozenList(("What", "Acceptance"))),
        links=linked("blocked_by", "0tm7zz00"),
    )
    found = findings_of(declared, FrozenList((task, blocker)), task)
    assert (
        Finding(
            Severity.WARN,
            f"{SUBJECT} 0tm7zy00",
            'Work starts once everything blocking it is built: { status_role = "review" } fails on 0tm7zz00 (via blocked_by 0tm7zz00)',
        )
        in found
    )


def test_broken_pairs_each_failed_rule_with_its_failure() -> None:
    declared = flow()
    issues = FrozenList((spec(), review("active")))
    ((rule, failure),) = broken(declared, issues, spec(), Move(spec(), spec()))
    assert rule.severity is Severity.WARN
    assert failure == Failure(
        PredicateStatusRole(Role.TERMINAL),
        IssueId(REVIEW),
        FrozenList((Step("children", IssueId(REVIEW)),)),
    )


def test_a_kind_the_flow_does_not_know_lacks_no_section() -> None:
    declared = flow()
    odd = issue("odd", "nothing", "done", FrozenList())
    assert findings_of(declared, FrozenList((odd,)), odd) == FrozenList()


def test_explaining_a_failure_names_its_path_only_when_it_has_one() -> None:
    bare = Failure(PredicateKind("spec"), IssueId("a"), FrozenList())
    assert explain(bare) == '{ kind = "spec" } fails on a'
    walked = Failure(
        PredicateKind("spec"),
        IssueId("a"),
        FrozenList((
            Step("children", IssueId("b")),
            Step("parent", IssueId("c")),
        )),
    )
    assert explain(walked) == (
        '{ kind = "spec" } fails on a (via children b, parent c)'
    )


def test_describing_a_predicate_uses_the_flow_syntax() -> None:
    kind = PredicateKind("spec")
    assert describe(PredicateStage('a"b')) == '{ stage = "a\\"b" }'
    assert describe(PredicateHas("x")) == '{ has = "x" }'
    assert describe(PredicateHasSection("Why")) == '{ has_section = "Why" }'
    assert describe(PredicateFrom(kind)) == '{ from = { kind = "spec" } }'
    assert describe(PredicateTo(kind)) == '{ to = { kind = "spec" } }'
    assert describe(PredicateNot(kind)) == '{ not = { kind = "spec" } }'
    assert describe(PredicateAll(FrozenList((kind, PredicateHas("x"))))) == (
        '{ all = [{ kind = "spec" }, { has = "x" }] }'
    )
    assert describe(PredicateAny(FrozenList())) == "{ any = [] }"
    assert describe(PredicateField("a", LiteralText("b"))) == (
        '{ field = { a = "b" } }'
    )
    assert describe(PredicateField("a", LiteralBool(value=True))) == (
        "{ field = { a = true } }"
    )
    assert describe(PredicateField("a", LiteralBool(value=False))) == (
        "{ field = { a = false } }"
    )


def test_describing_a_traversal_names_its_quantifier() -> None:
    none = PredicateAcross(Quantifier.NONE, "children", PredicateKind("x"))
    assert describe(none) == (
        '{ none = { via = "children", where = { kind = "x" } } }'
    )
    every = PredicateAcross(Quantifier.ALL, "p", PredicateStage("s"))
    assert describe(every) == (
        '{ all = { via = "p", where = { stage = "s" } } }'
    )
