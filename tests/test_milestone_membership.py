from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.flow.root import load
from home.core.flow.snapshot import Inputs, Snapshot, snapshot_of
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import Datum, Issue, Text
from home.core.issue.observation import Observation, Valid
from home.core.issue_ids import IssueId, IssueKey
from home.core.milestone.membership import closes, tallied
from home.core.milestone.root import Tally
from home.core.project import listed
from tests.helpers import ROOT

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

PROJECT = ProjectId("7r5n23")

SPEC = "10"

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


def test_terminal_and_dropped_issues_close() -> None:
    assert closes(flow(), spec("done"))
    assert closes(flow(), spec("dropped"))
    assert not closes(flow(), spec("open"))


def test_a_tally_counts_open_and_closed_members_by_title_in_order() -> None:
    issues = FrozenList((
        spec(),
        spec("done"),
        lone("Alpha"),
        issue("31", "task", "open", "Beta"),
    ))
    assert tallied(flow(), issues, PROJECT) == FrozenOrderedDict([
        ("Alpha", Tally(open=1, closed=0)),
        ("Beta", Tally(open=2, closed=1)),
    ])
    assert tallied(flow(), issues, ProjectId("m80000")) == FrozenOrderedDict()
