from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.canvas.root import (
    CanvasFile,
    CanvasKey,
    CanvasName,
    canvas_file_parse,
)
from home.core.canvas.stray import Held, Stray, StrayReason
from home.core.flow.check import (
    canvas_named,
    canvases,
    check,
    listed,
    providers,
    unavailable,
)
from home.core.flow.findings import Finding
from home.core.flow.given import Fetched, Listed
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Severity
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import Issue, Section, Text
from home.core.issue.observation import Invalid, Observation, Unreadable, Valid
from home.core.issue_ids import IssueId, IssueKey
from home.core.project import listed as projects_listed
from home.core.refusal import Refused
from home.core.tracker import Issuers
from tests.helpers import ROOT

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7r5n23")

SPEC = "0tm7zt00"

REVIEW = "0tm7zx0c"

TASK = "0tm7zy00"

BLOCKER = "0tm7zz00"

NO_EXTRA: FrozenList[Observation] = FrozenList()

CANVAS_TEXT = (
    '{"written": 1, "by": "me", "canvas": {"title": "Plan", "blocks": []}}'
)


def project_table(key: str, name: str, provides: str = "") -> str:
    return f'[projects.{key}]\nname = "{name}"\ntitle = "{name}"\nroot = "{ROOT}"\nprovides = [{provides}]\n'


def quoted(word: str) -> str:
    return f'"{word}"'


def issue(
    name: str,
    kind: str,
    status: str,
    headings: FrozenList[str],
    links: FrozenOrderedDict[str, FrozenList[IssueKey]] | None = None,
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
        links if links is not None else FrozenOrderedDict(),
        "",
        FrozenList(Section(heading, "") for heading in headings),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
        FrozenList(),
    )


def observed(made: Issue) -> Observation:
    return Observation(Valid(made, body_of("")))


def parented(target: str) -> FrozenOrderedDict[str, FrozenList[IssueKey]]:
    return FrozenOrderedDict([
        ("parent", FrozenList((IssueKey(PROJECT, IssueId(target)),)))
    ])


def spec() -> Issue:
    return issue(
        SPEC,
        "spec",
        "done",
        FrozenList(("Problem", "Intended design", "Acceptance")),
    )


def review(status: str) -> Observation:
    made = replace(
        issue(
            REVIEW,
            "review",
            status,
            FrozenList(("Scope", "Findings")),
            parented(SPEC),
        ),
        fields=FrozenOrderedDict([("focus", Text("design"))]),
    )
    return observed(made)


def home(
    flow_text: str = FLOW_TEXT,
    status: str = "active",
    extra: FrozenList[Observation] = NO_EXTRA,
    tables: str = "",
) -> Snapshot:
    listing = projects_listed(
        f"{flow_text}\n{project_table(str(PROJECT), 'conductor')}{tables}"
    )
    return snapshot_of(
        Inputs(
            load(flow_text),
            listing,
            FrozenList((observed(spec()), review(status), *extra)),
            FrozenList(),
            Issuers(),
        )
    )


def subject(name: str) -> str:
    return f"conductor {name}"


def strict() -> str:
    return FLOW_TEXT.replace(
        'message = "A spec is done only after a design review"\nseverity = "warn"',
        'message = "A spec is done only after a design review"\nseverity = "error"',
        1,
    )


def canvas_key(name: str) -> CanvasKey:
    return CanvasKey(PROJECT, IssueId(SPEC), CanvasName(name))


def canvas_file() -> CanvasFile:
    parsed = canvas_file_parse(CANVAS_TEXT)
    assert isinstance(parsed, CanvasFile)
    return parsed


def test_a_broken_rule_reports_at_its_severity_with_its_explanation() -> None:
    report = check(home())
    assert report.findings == FrozenList((
        Finding(
            Severity.WARN,
            subject(SPEC),
            'A spec is done only after a design review: { status_role = "terminal" } fails on 0tm7zx0c (via children 0tm7zx0c)',
        ),
        Finding(Severity.WARN, subject(REVIEW), 'lacks the section "Verdict"'),
    ))
    assert not report.failed()
    assert check(home(strict())).failed()
    assert not check(home(strict(), "done")).failed()


def test_structural_problems_fail_the_check() -> None:
    tables = project_table(
        "m800gj", "standards", quoted("rust")
    ) + project_table("m80000", "other", quoted("rust"))
    report = check(home(status="in-progress", tables=tables))
    assert report.failed()
    assert [
        (finding.subject, finding.message)
        for finding in report.findings
        if finding.severity is Severity.ERROR
    ] == [
        (
            None,
            'profile "rust" is provided by more than one project: other, standards',
        ),
        (subject(REVIEW), 'status: no status is called "in-progress"'),
    ]


def test_a_flow_that_does_not_load_is_the_only_finding() -> None:
    refused = load('default_kind = "chore"\n')
    assert isinstance(refused, Refused)
    snapshot = snapshot_of(
        Inputs(
            refused,
            projects_listed(project_table(str(PROJECT), "conductor")),
            FrozenList(),
            FrozenList(),
            Issuers(),
        )
    )
    report = check(snapshot)
    assert report.failed()
    assert report.findings == FrozenList((
        Finding(Severity.ERROR, None, refused.reason),
    ))


def test_the_text_lists_each_finding_and_the_counts() -> None:
    assert check(home(status="done")).text() == (
        'warn   conductor 0tm7zx0c  lacks the section "Verdict"\n0 errors, 1 warnings\n'
    )


def test_an_active_issue_whose_blocker_isn_t_built_warns() -> None:
    blocked: FrozenOrderedDict[str, FrozenList[IssueKey]] = FrozenOrderedDict([
        ("blocked_by", FrozenList((IssueKey(PROJECT, IssueId(BLOCKER)),)))
    ])
    task = issue(
        TASK, "task", "active", FrozenList(("What", "Acceptance")), blocked
    )
    blocker = issue(BLOCKER, "task", "open", FrozenList(("What", "Acceptance")))
    report = check(
        home(
            status="done", extra=FrozenList((observed(task), observed(blocker)))
        )
    )
    warned = Finding(
        Severity.WARN,
        subject(TASK),
        'Work starts once everything blocking it is built: { status_role = "review" } fails on 0tm7zz00 (via blocked_by 0tm7zz00)',
    )
    assert warned in report.findings


def test_a_check_reports_unread_files_as_errors() -> None:
    unread = replace(home(), unread=FrozenList(("issues/x: denied",)))
    assert (
        Finding(Severity.ERROR, None, "issues/x: denied")
        in check(unread).findings
    )


def test_profiles_provided_twice_name_their_projects_in_listing_order() -> None:
    tables = (
        project_table("m800gj", "b", quoted("rust"))
        + project_table("m80000", "a", quoted("rust"))
        + project_table("m80001", "c", quoted("go"))
    )
    listing = projects_listed(FLOW_TEXT + tables)
    assert providers(listing.projects) == FrozenList((
        'profile "rust" is provided by more than one project: a, b',
    ))


def test_unavailable_trackers_are_errors_without_a_subject() -> None:
    assert unavailable(FrozenList(("no token",))) == FrozenList((
        Finding(Severity.ERROR, None, "no token"),
    ))


def test_a_canvas_is_named_with_its_issue() -> None:
    assert canvas_named(home(), canvas_key("plan")) == (
        f"canvas plan of {subject(SPEC)}"
    )


def test_a_canvas_the_store_lists_but_cannot_return_is_an_error() -> None:
    key = canvas_key("plan")
    held = Held(FrozenList((Fetched(key, None),)), FrozenList())
    assert canvases(home(), held, {}) == FrozenList((
        Finding(
            Severity.ERROR,
            canvas_named(home(), key),
            "the store lists it but returns nothing",
        ),
    ))


def test_a_canvas_whose_issue_was_refused_or_not_looked_up_says_so() -> None:
    key = canvas_key("plan")
    held = Held(FrozenList((Fetched(key, canvas_file()),)), FrozenList())
    issue_key = IssueKey(PROJECT, IssueId(SPEC))
    refused = {issue_key: Refused("gone")}
    assert [finding.message for finding in canvases(home(), held, refused)] == [
        "gone: write the canvas under an issue that exists, or remove it"
    ]
    assert [finding.message for finding in canvases(home(), held, {})] == [
        f"{SPEC} wasn't looked up: write the canvas under an issue that exists, or remove it"
    ]
    found = {issue_key: observed(spec())}
    assert canvases(home(), held, found) == FrozenList()


def test_an_unreadable_canvas_and_a_stray_are_errors() -> None:
    key = canvas_key("plan")
    held = Held(
        FrozenList((Fetched(key, Refused("unreadable")),)),
        FrozenList((Stray("issues/x/y", StrayReason.UNNAMED),)),
    )
    unreadable, stray = canvases(home(), held, {})
    assert unreadable.message == "unreadable"
    assert stray.subject == "issues/x/y"
    assert stray.message == str(StrayReason.UNNAMED)
    assert canvases(home(), Refused("offline"), {}) == FrozenList((
        Finding(Severity.ERROR, None, "canvases: offline"),
    ))


def test_a_listing_reports_refusals_and_invalid_records() -> None:
    record = Unreadable(IssueId("bad"), PROJECT, None, None, None, "no title")
    records = FrozenList((Observation(Invalid(record)), observed(spec())))
    held = FrozenList((
        Listed(PROJECT, records),
        Listed(PROJECT, Refused("rate limited")),
    ))
    assert listed(home(), held) == FrozenList((
        Finding(Severity.ERROR, subject("bad"), "no title"),
        Finding(Severity.ERROR, "conductor", "rate limited"),
    ))
