from dataclasses import replace
from pathlib import Path

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import Backends, Selection
from home.core.clock import UnixMillis
from home.core.flow.graph import Problem
from home.core.flow.root import load
from home.core.flow.snapshot import (
    Inputs,
    Recorded,
    Snapshot,
    TrackerConfigured,
    TrackerMarkdown,
    named,
    select,
    snapshot_of,
    subject,
    tracker_of,
    writable,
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
from home.core.issue_ids import IssueId, IssueKey
from home.core.project import Project, listed
from home.core.refusal import Refused
from home.core.tracker import Issuers
from tests.helpers import ROOT

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

FOLDER = ProjectId("7w85je")

TASK = "0tm7zx0d"

PROJECTS = (
    f'\n[projects.{FOLDER}]\nname = "home"\ntitle = "Home"\n'
    'root = "e22b7f7b2976650400965d4147ba771675f96076"\n[projects.Bad]\n'
)

UNREAD = "issues/x/y.md: denied"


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
        FrozenList(),
    )


def observed(status: str) -> Observation:
    return Observation(Valid(task(status), body_of("")))


def flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def inputs(reading: Flow | Refused, *records: Recorded) -> Inputs:
    return Inputs(
        reading,
        listed(FLOW_TEXT + PROJECTS),
        FrozenList(records),
        FrozenList((UNREAD,)),
        Issuers(),
    )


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
    assert snapshot.unread == FrozenList((UNREAD,))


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


def test_a_problem_record_reads_as_an_invalid_observation() -> None:
    problem = Problem(FOLDER, TASK, None, "unreadable")
    snapshot = snapshot_of(inputs(flow(), problem))
    key = IssueKey(FOLDER, IssueId(TASK))
    reading = snapshot.reading(key)
    assert reading is not None
    assert reading.state == Invalid(
        Unreadable(IssueId(TASK), FOLDER, None, None, None, "unreadable")
    )
    assert snapshot.reading(IssueKey(FOLDER, IssueId("other"))) is None
    assert snapshot.observation(FOLDER, IssueId(TASK)) is None
    assert [seen.id() for seen in snapshot.listed(FOLDER)] == [IssueId(TASK)]
    assert snapshot.issues() == FrozenOrderedDict()


def test_a_problem_record_with_an_unreadable_name_is_not_listed() -> None:
    problem = Problem(FOLDER, "not a slug", None, "unreadable")
    snapshot = snapshot_of(inputs(flow(), problem))
    assert snapshot.listed(FOLDER) == FrozenList()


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
    assert sum(len(group) for group in gone.issues().values()) == 1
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
            replace(
                task("open"), id=IssueId("0tm7zx0e"), created=UnixMillis(3)
            ),
            body_of(""),
        )
    )
    unstamped = Observation(
        Valid(replace(task("open"), id=IssueId("0tm7zx0c")), body_of(""))
    )
    snapshot = snapshot_of(inputs(flow(), unstamped, first, second))
    order = [seen.id() for seen in snapshot.listed(FOLDER)]
    assert order == [IssueId("0tm7zx0e"), IssueId(TASK), IssueId("0tm7zx0c")]
    assert snapshot.issues() == FrozenOrderedDict((
        (FOLDER, snapshot.listed(FOLDER)),
    ))


def test_a_project_is_named_by_its_name_or_by_its_id() -> None:
    snapshot = home()
    assert named(snapshot, FOLDER) == "home"
    assert named(snapshot, ProjectId("000000")) == "000000"
    assert subject(snapshot, FOLDER, TASK) == f"home {TASK}"


def configured() -> Project:
    return Project(
        ProjectId("000002"),
        "remote",
        "Remote",
        ROOT,
        backends=Backends(tracker=Selection("github", "team/issues")),
    )


def test_a_project_with_a_tracker_is_configured_and_one_without_is_markdown() -> (
    None
):
    assert tracker_of(configured()) == TrackerConfigured(configured())
    assert tracker_of(replace(configured(), backends=Backends())) == (
        TrackerMarkdown()
    )
    snapshot = replace(
        home(),
        listing=replace(
            home().listing,
            projects=FrozenList((*home().listing.projects, configured())),
        ),
    )
    assert select(snapshot, FOLDER) == TrackerMarkdown()
    assert select(snapshot, configured().key) == TrackerConfigured(configured())
    assert select(snapshot, ProjectId("000009")) is None


def test_only_a_markdown_project_takes_local_issue_writes() -> None:
    snapshot = replace(
        home(),
        listing=replace(
            home().listing,
            projects=FrozenList((*home().listing.projects, configured())),
        ),
    )
    assert writable(snapshot, FOLDER) is None
    assert writable(snapshot, configured().key) == Refused(
        "edit this issue in the configured tracker; local issue writes are disabled for this project"
    )
    assert writable(snapshot, ProjectId("000009")) == Refused(
        "local issue writes require a valid project configuration"
    )
