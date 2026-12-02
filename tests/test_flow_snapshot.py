from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.clock import UnixMillis
from home.core.flow.root import load
from home.core.flow.snapshot import (
    Inputs,
    Snapshot,
    issue_id_named,
    named,
    snapshot_of,
    subject,
    untracked,
)
from home.core.flow.vocabulary import Flow
from home.core.ids import ProjectId
from home.core.issue.body import body_of
from home.core.issue.model import Entry, Issue, Status
from home.core.issue.observation import (
    Deleted,
    Invalid,
    Observation,
    Unavailable,
    Unreadable,
    Valid,
)
from home.core.issue_ids import IssueId
from home.core.project import listed
from home.core.refusal import Refused

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

FOLDER = ProjectId("7w85je")

BARE = ProjectId("7w85jf")

TASK = "24"

PROJECTS = (
    f'\n[projects.{FOLDER}]\nname = "home"\ntitle = "Home"\n'
    'root = "e22b7f7b2976650400965d4147ba771675f96076"\n'
    f'[projects.{FOLDER}.backends.tracker]\nadapter = "github"\nresource = "owner/repo"\n'
    f'[projects.{BARE}]\nname = "bare"\ntitle = "Bare"\n'
    'root = "e22b7f7b2976650400965d4147ba771675f96076"\n[projects.Bad]\n'
)


def task(status: str) -> Issue:
    return Issue(
        IssueId(TASK),
        FOLDER,
        None,
        "Write it",
        "task",
        status,
        None,
        FrozenOrderedDict(),
        FrozenOrderedDict(),
        "",
        FrozenList(),
        FrozenList(),
        FrozenList(),
        FrozenList(),
        "",
    )


def observed(status: str) -> Observation:
    return Observation(Valid(task(status), body_of("")))


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def inputs(reading: Flow | Refused, *records: Observation) -> Inputs:
    return Inputs(reading, listed(FLOW_TEXT + PROJECTS), FrozenList(records))


def home(status: str = "open") -> Snapshot:
    return snapshot_of(inputs(flow(), observed(status)))


def statuses(snapshot: Snapshot) -> list[str]:
    return [issue.status for issue in snapshot.graph.issues]


def messages(snapshot: Snapshot) -> list[str]:
    seen = snapshot.observation(FOLDER, IssueId(TASK))
    assert seen is not None
    return [finding.message for finding in seen.flow_findings]


def test_a_home_reads_its_projects_and_issues_and_says_what_it_could_not_read() -> (
    None
):
    snapshot = home()
    found = snapshot.project("home")
    assert found is not None
    assert found.key == FOLDER
    assert snapshot.project(str(FOLDER)) == found
    assert snapshot.project("Bad") is None
    assert statuses(snapshot) == ["open"]
    assert snapshot.listing.problems == FrozenList((
        "home.toml [projects.Bad]: the table's key is not a project id of 6 base 32 digits",
    ))


def test_a_flow_that_does_not_load_reads_no_issues_and_says_where_it_is() -> (
    None
):
    snapshot = snapshot_of(
        inputs(Refused("home.toml: not found"), observed("open"))
    )
    assert snapshot.flow == Refused("home.toml: not found")
    assert statuses(snapshot) == []
    assert snapshot.graph.problems == FrozenList()
    assert snapshot.with_(observed("ready")).graph.issues == FrozenList()


def test_a_home_with_a_changed_issue_replaces_its_previous_observation() -> (
    None
):
    snapshot = home()
    moved = snapshot.with_(observed("ready"))
    assert len(moved.records) == 1
    assert statuses(moved) == ["ready"]
    assert statuses(snapshot) == ["open"]


def test_an_invalid_record_remains_addressable() -> None:
    snapshot = home("undeclared")
    seen = snapshot.observation(FOLDER, IssueId(TASK))
    assert seen is not None
    assert isinstance(seen.state, Invalid)
    assert seen.state.record.title == "Write it"
    assert snapshot.issue(FOLDER, IssueId(TASK)) is None


def test_inaccessible_and_deleted_records_keep_their_last_known_content() -> (
    None
):
    snapshot = home()
    record = Unreadable(
        IssueId(TASK),
        FOLDER,
        "Last seen title",
        "Last seen body",
        UnixMillis(100),
        "access is unavailable",
    )
    gone = snapshot.with_(Observation(Unavailable(record)))
    seen = gone.observation(FOLDER, IssueId(TASK))
    assert seen is not None
    assert seen.state == Unavailable(record)
    assert seen.flow_findings != FrozenList()
    assert gone.issue(FOLDER, IssueId(TASK)) is None
    assert len(gone.listed(FOLDER)) == 1
    confirmed = gone.with_(
        Observation(Deleted(replace(record, reason="deletion confirmed")))
    )
    assert confirmed.graph.problems == FrozenList()
    deleted = confirmed.observation(FOLDER, IssueId(TASK))
    assert deleted is not None
    assert isinstance(deleted.state, Deleted)
    assert deleted.state.record.title == "Last seen title"


def test_flow_invalid_values_and_findings_remain_with_the_observation() -> None:
    snapshot = home()
    assert messages(snapshot) != []
    changed = replace(
        observed("open"), state=Valid(task("undeclared"), body_of(""))
    )
    invalid = snapshot.with_(changed)
    seen = invalid.observation(FOLDER, IssueId(TASK))
    assert seen is not None
    assert isinstance(seen.state, Invalid)
    assert seen.state.record.title == "Write it"


def with_tracker_move(by: str) -> Snapshot:
    moved = replace(
        task("active"),
        log=FrozenList((
            Entry(
                "2026-11-03T08:00:00Z", by, Status("review", "active"), "moved"
            ),
        )),
    )
    return home().with_(Observation(Valid(moved, body_of(""))))


def test_a_move_the_tracker_made_is_checked_against_the_rules_like_any_other_move() -> (
    None
):
    starts = "Work starts once everything blocking it is built"
    assert any(
        message.startswith(starts)
        for message in messages(with_tracker_move("github"))
    )
    assert not any(
        message.startswith(starts)
        for message in messages(with_tracker_move("laptop·cli"))
    )


def test_a_cataloged_project_replaces_its_records_and_holds_when_partial() -> (
    None
):
    snapshot = home()
    refused = snapshot.cataloged(FOLDER, Refused("rate limited"))
    assert refused.records == FrozenList()
    assert FOLDER in refused.partial
    complete = refused.cataloged(FOLDER, FrozenList((observed("ready"),)))
    assert statuses(complete) == ["ready"]
    assert FOLDER not in complete.partial


def test_the_issues_of_a_project_come_in_creation_order() -> None:
    first = Observation(
        Valid(replace(task("open"), created=UnixMillis(5)), body_of(""))
    )
    second = Observation(
        Valid(
            replace(task("open"), id=IssueId("25"), created=UnixMillis(3)),
            body_of(""),
        )
    )
    unstamped = Observation(
        Valid(replace(task("open"), id=IssueId("23")), body_of(""))
    )
    snapshot = snapshot_of(inputs(flow(), unstamped, first, second))
    order = [seen.id() for seen in snapshot.listed(FOLDER)]
    assert order == [IssueId("25"), IssueId(TASK), IssueId("23")]


def test_a_project_is_named_by_its_name_or_by_its_id() -> None:
    snapshot = home()
    assert named(snapshot, FOLDER) == "home"
    assert named(snapshot, ProjectId("000000")) == "000000"
    assert subject(snapshot, FOLDER, TASK) == f"home {TASK}"


def test_a_project_with_a_github_tracker_is_tracked_and_one_without_is_not() -> (
    None
):
    snapshot = home()
    assert FOLDER in snapshot.ids.tracked
    assert BARE not in snapshot.ids.tracked
    assert untracked(snapshot, FOLDER) is None
    assert untracked(snapshot, BARE) == Refused("bare has no GitHub tracker")
    assert untracked(snapshot, ProjectId("000009")) == Refused(
        "000009 has no GitHub tracker"
    )


def test_an_issue_id_is_read_through_the_tracker_of_its_project() -> None:
    snapshot = home()
    assert issue_id_named(snapshot, FOLDER, "home", "146") == IssueId("146")
    assert issue_id_named(snapshot, FOLDER, "home", "nope") == Refused(
        '"nope" is no issue ID of home'
    )
    assert issue_id_named(snapshot, BARE, "bare", "146") == Refused(
        "bare has no GitHub tracker"
    )


def test_an_issue_id_that_is_a_project_and_an_id_says_how_to_name_it() -> None:
    assert issue_id_named(home(), FOLDER, "home", "bare/146") == Refused(
        '"bare/146" is no issue ID of home: name another project\'s issue as <project> <id>, like "bare 146"'
    )
    assert issue_id_named(home(), FOLDER, "home", "gone/146") == Refused(
        '"gone/146" is no issue ID of home'
    )
