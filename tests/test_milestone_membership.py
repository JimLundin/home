from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.change import Change, MutationRelate, MutationSet
from home.core.flow.findings import Finding
from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow, Severity
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import Datum, Issue, Text
from home.core.issue.observation import Observation, Valid
from home.core.issue_ids import IssueId, IssueKey
from home.core.milestone import membership
from home.core.milestone.membership import (
    Follower,
    Membership,
    closes,
    findings,
    followers,
    members,
    refusal,
    tallied,
)
from home.core.milestone.root import Kept, Milestone, Record, State, Tally
from home.core.project import listed
from home.core.refusal import Refused
from tests.helpers import ROOT

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7r5n23")

SPEC = "10"

CHILD = "23"

LONE = "30"

TABLE = f'[projects.{PROJECT}]\nname = "conductor"\ntitle = "Conductor"\nroot = "{ROOT}"\n[projects.{PROJECT}.backends.tracker]\nadapter = "github"\nresource = "owner/repo"\n'


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def issue(
    name: str,
    kind: str,
    status: str,
    milestone: str | None = None,
    parent: str | None = None,
) -> Issue:
    fields = FrozenOrderedDict[str, Datum](
        [("milestone", Text(milestone))] if milestone is not None else []
    )
    links = FrozenOrderedDict[str, FrozenList[IssueKey]](
        [("parent", FrozenList((IssueKey(PROJECT, IssueId(parent)),)))]
        if parent is not None
        else []
    )
    return Issue(
        IssueId(name),
        PROJECT,
        None,
        name,
        kind,
        status,
        None,
        fields,
        links,
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
    )


def spec(status: str = "open", milestone: str | None = "Beta") -> Issue:
    return issue(SPEC, "spec", status, milestone)


def child(status: str = "open", milestone: str | None = None) -> Issue:
    return issue(CHILD, "task", status, milestone, SPEC)


def lone(milestone: str | None = "Beta") -> Issue:
    return issue(LONE, "task", "open", milestone)


def home(*issues: Issue) -> Snapshot:
    return snapshot_of(
        Inputs(
            flow(),
            listed(f"{FLOW_TEXT}\n{TABLE}"),
            FrozenList(
                Observation(Valid(made, body_of(""))) for made in issues
            ),
        )
    )


def record(title: str, state: State = State.OPEN) -> Record:
    return Record(title.lower(), Milestone(title, None, state, ""))


def held(*records: Record) -> FrozenList[Record]:
    return FrozenList(records)


def change(target: Issue, *mutations: MutationSet | MutationRelate) -> Change:
    observation = Observation(Valid(target, body_of("")))
    return Change(observation, created=False, mutations=FrozenList(mutations))


def test_a_child_belongs_to_the_milestone_of_the_issue_it_follows() -> None:
    issues = FrozenList((spec(), child(), lone(None)))
    assert membership.of(flow(), issues, child()) == Membership(PROJECT, "Beta")
    assert membership.of(flow(), issues, spec()) == Membership(PROJECT, "Beta")
    assert membership.of(flow(), issues, lone(None)) is None
    assert membership.of(flow(), FrozenList((child(),)), child()) is None


def test_members_are_the_issues_that_belong_to_a_titled_milestone() -> None:
    issues = FrozenList((spec(), child(), lone("Other")))
    assert members(flow(), issues, PROJECT, "Beta") == FrozenList((
        spec(),
        child(),
    ))
    assert members(flow(), issues, PROJECT, "Missing") == FrozenList()


def test_terminal_and_dropped_issues_close() -> None:
    assert closes(flow(), spec("done"))
    assert closes(flow(), spec("dropped"))
    assert not closes(flow(), spec("open"))


def test_a_tally_counts_open_and_closed_members_by_title_in_order() -> None:
    issues = FrozenList((
        spec(),
        child("done"),
        lone("Alpha"),
        issue("31", "task", "open", "Beta"),
    ))
    assert tallied(flow(), issues, PROJECT) == FrozenOrderedDict([
        ("Alpha", Tally(open=1, closed=0)),
        ("Beta", Tally(open=2, closed=1)),
    ])
    assert tallied(flow(), issues, ProjectId("m80000")) == FrozenOrderedDict()


def test_setting_a_milestone_makes_the_children_follow() -> None:
    issues = FrozenList((spec(), child(), lone()))
    moved = change(spec(), MutationSet("milestone", Text("Beta")))
    assert followers(flow(), issues, moved) == FrozenList((
        Follower(child(), "Beta"),
    ))
    unrelated = change(spec(), MutationSet("priority", Text("high")))
    assert followers(flow(), issues, unrelated) == FrozenList()


def test_reparenting_makes_the_issue_follow_its_new_parent() -> None:
    issues = FrozenList((spec(), child()))
    related = change(
        child(), MutationRelate("parent", many=False, targets=FrozenList())
    )
    assert followers(flow(), issues, related) == FrozenList((
        Follower(child(), "Beta"),
    ))
    assert followers(flow(), FrozenList(), related) == FrozenList()
    blocking = change(
        child(), MutationRelate("blocked_by", many=True, targets=FrozenList())
    )
    assert followers(flow(), issues, blocking) == FrozenList()


def test_setting_the_parent_makes_the_issue_follow_its_new_parent() -> None:
    issues = FrozenList((spec(), child()))
    related = change(child(), MutationSet("parent", Text(SPEC)))
    assert followers(flow(), issues, related) == FrozenList((
        Follower(child(), "Beta"),
    ))


def test_an_issue_that_follows_a_spec_of_another_project_has_no_followers() -> (
    None
):
    abroad = replace(
        child(),
        links=FrozenOrderedDict({
            "parent": FrozenList((
                IssueKey(ProjectId("m80000"), IssueId(SPEC)),
            ))
        }),
    )
    issues = FrozenList((spec(), abroad))
    related = change(
        abroad, MutationRelate("parent", many=False, targets=FrozenList())
    )
    assert followers(flow(), issues, related) == FrozenList()


def test_an_issue_with_its_own_milestone_and_a_parent_is_refused() -> None:
    snapshot = home(spec(), child(milestone="Gamma"))
    assert refusal(snapshot, child(milestone="Gamma"), None) == (
        f"conductor {CHILD} follows the milestone of its spec conductor {SPEC} and takes none of its own"
    )
    assert refusal(snapshot, child(), held(record("Beta"))) is None


def test_a_milestone_title_must_be_held_by_the_project() -> None:
    snapshot = home(lone())
    assert refusal(snapshot, lone(None), None) is None
    assert refusal(snapshot, lone(), None) is None
    assert refusal(snapshot, lone(), held(record("Beta"))) is None
    assert refusal(snapshot, lone(), held(record("Alpha"))) == (
        'conductor has no milestone "Beta"; its milestones are "Alpha"'
    )
    assert refusal(snapshot, lone(), Refused("denied")) == (
        "its milestones can't be read: denied"
    )


def test_a_refusal_without_a_flow_only_checks_the_milestones() -> None:
    snapshot = replace(home(lone()), flow=Refused("no flow"))
    assert refusal(snapshot, lone(), held()) == (
        'conductor has no milestones, so none is "Beta"'
    )


def test_findings_report_follow_conflicts_and_unknown_titles() -> None:
    snapshot = home(spec(), child(milestone="Gamma"), lone("Alpha"))
    kept = FrozenList((Kept(PROJECT, held(record("Beta"))),))
    assert findings(snapshot, kept) == FrozenList((
        Finding(
            Severity.ERROR,
            f"conductor {CHILD}",
            f"follows the milestone of its spec conductor {SPEC} and takes none of its own",
        ),
        Finding(
            Severity.ERROR,
            f"conductor {LONE}",
            'conductor has no milestone "Alpha"; its milestones are "Beta"',
        ),
    ))


def test_findings_name_a_project_whose_milestones_cannot_be_read() -> None:
    kept = FrozenList((Kept(PROJECT, Refused("denied")),))
    assert findings(home(lone()), kept) == FrozenList((
        Finding(
            Severity.ERROR, "conductor", "its milestones can't be read: denied"
        ),
    ))
    assert findings(home(lone()), FrozenList()) == FrozenList()


def test_a_closed_milestone_warns_for_each_member_still_open() -> None:
    snapshot = home(spec(milestone="Old"), child(), lone("Old"))
    kept = FrozenList((Kept(PROJECT, held(record("Old", State.CLOSED))),))
    assert findings(snapshot, kept) == FrozenList(
        Finding(
            Severity.WARN,
            'conductor milestone "Old"',
            f"is closed but conductor {name} is still open",
        )
        for name in (SPEC, CHILD, LONE)
    )
    done = home(lone(None))
    assert findings(done, kept) == FrozenList()
    unread = FrozenList((Kept(PROJECT, Refused("denied")),))
    assert findings(done, unread) == FrozenList()


def test_findings_are_empty_without_a_flow() -> None:
    snapshot = replace(home(lone()), flow=Refused("no flow"))
    kept = FrozenList((Kept(PROJECT, held()),))
    assert findings(snapshot, kept) == FrozenList()
