from dataclasses import replace

from ordered import FrozenList, FrozenOrderedDict, FrozenOrderedSet

from home.core.backend.root import Backends, Selection
from home.core.clock import UnixMillis
from home.core.flow.graph import Graph
from home.core.flow.snapshot import Snapshot
from home.core.flow.vocabulary import Severity
from home.core.github.access import Repository, repository_parse
from home.core.github.log import Posted
from home.core.github.mapping.root import (
    AUTHORITY,
    TrackerMapping,
    logged,
    moved_by_github,
    selected,
)
from home.core.github.native import Elsewhere, Here
from home.core.issue.model import Bool, Entry, Status, issue_text, issue_texts
from home.core.issue.observation import Invalid, Locator
from home.core.issue_ids import IssueId, IssueKey
from home.core.project import Listing, Project
from home.core.refusal import Refused
from home.core.tracker import Ids
from tests.github_mapping import (
    HERE,
    REMOTE,
    body_text,
    editable,
    errors,
    flow_of,
    read,
    record,
    with_native,
)
from tests.helpers import ROOT


def test_a_direct_issue_uses_declared_defaults_and_native_fields() -> None:
    observation = read(record())
    issue = editable(observation)
    assert str(issue.id) == "42"
    assert issue.title == "Edited in GitHub"
    assert issue.body == "## What\nRead this"
    assert [(item.done, item.text) for item in issue.checklist] == [
        (True, "Finished")
    ]
    assert issue.created == UnixMillis(1000)
    assert issue_text(issue, "created") == "1970-01-01T00:00:01Z"
    assert issue.kind == "task"
    assert issue.status == "open"
    assert issue.stage is None
    assert issue_text(issue, "priority") == "normal"
    assert list(issue_texts(issue, "labels")) == ["Customer report"]
    assert observation.revision is not None
    assert observation.locator == Locator("owner/repo", None)
    assert issue.branch == "issue/42"
    assert issue.log == FrozenList()


def test_the_issue_type_and_the_board_hold_kind_stage_status_and_priority() -> (
    None
):
    changed = with_native(
        record(),
        labels=FrozenList(["bug", "needs-review"]),
        held=FrozenOrderedDict({
            "Stage": "build",
            "Status": "ready",
            "Priority": "high",
        }),
        issue_type="Spec",
    )
    issue = editable(read(changed))
    assert issue.kind == "spec"
    assert issue.stage == "build"
    assert issue.status == "ready"
    assert issue_text(issue, "priority") == "high"
    assert list(issue_texts(issue, "labels")) == ["bug", "needs-review"]


def test_an_unknown_issue_type_reads_as_the_default_kind() -> None:
    issue = editable(read(with_native(record(), issue_type="Mystery")))
    assert issue.kind == "task"


def test_a_board_status_off_the_project_s_board_leaves_the_issue_visible() -> (
    None
):
    observed = read(
        with_native(record(), held=FrozenOrderedDict({"Status": "someday"}))
    )
    match observed.state:
        case Invalid(problem):
            assert problem.title == "Edited in GitHub"
            assert problem.body is not None
            assert "## What" in problem.body
            assert str(problem.id) == "42"
        case _:
            raise AssertionError(observed)
    assert any("someday" in message for message in errors(observed))


def test_native_close_and_reopen_use_only_declared_defaults() -> None:
    options = "[defaults]\nopen='ready'\ncompleted='done'\nnot_planned='dropped'\nclosed='dropped'"
    for is_open, reason, expected in (
        (True, None, "ready"),
        (False, None, "dropped"),
        (False, "completed", "done"),
        (False, "not_planned", "dropped"),
        (True, "reopened", "ready"),
    ):
        changed = with_native(record(), open=is_open, reason=reason)
        assert editable(read(changed, options)).status == expected
    unknown = with_native(record(), open=False, reason="duplicate")
    observed = read(unknown, options)
    assert isinstance(observed.state, Invalid)
    assert errors(observed)[:1] == [
        'unsupported native state reason "duplicate" without a board Status'
    ]
    open_but_completed = with_native(record(), open=True, reason="completed")
    assert isinstance(read(open_but_completed, options).state, Invalid)


def test_explicit_status_requires_matching_open_state_but_native_reason_is_advisory() -> (
    None
):
    changed = with_native(
        record(), held=FrozenOrderedDict({"Status": "dropped"})
    )
    conflict = read(changed)
    assert isinstance(conflict.state, Invalid)
    assert errors(conflict) == [
        'board Status "dropped" conflicts with native open state'
    ]
    closed = with_native(
        changed,
        open=False,
        reason="duplicate",
        held=FrozenOrderedDict({"Status": "dropped"}),
    )
    observed = read(closed)
    assert editable(observed).status == "dropped"
    assert [
        (finding.severity, finding.message) for finding in observed.findings
    ] == [
        (
            Severity.WARN,
            'native state reason "duplicate" differs from board Status "dropped"',
        )
    ]


def test_a_closed_issue_whose_board_status_has_another_role_reads_the_status_of_its_close() -> (
    None
):
    changed = with_native(
        record(),
        open=False,
        reason="completed",
        held=FrozenOrderedDict({"Status": "ready"}),
    )
    observed = read(changed)
    assert editable(observed).status == "done"
    assert observed.findings == FrozenList()


def test_one_final_footer_supplies_typed_fields_and_relations_by_issue_id_outside_the_body() -> (
    None
):
    body = "## What\nAn example\n\n````text\n```project-data\nexample only\n```\n````\n\n## Checklist\n- [ ] inspect\n\n~~~project-data\nschema = 1\n[fields]\nbranch='decision-work'\nmethod='prototype'\n[relations]\nparent='712'\n~~~\n\n"
    changed = with_native(record(body), issue_type="Decision")
    observed = read(changed)
    issue = editable(observed)
    assert issue.branch == "decision-work"
    assert issue_text(issue, "method") == "prototype"
    assert issue.links.get("parent") == FrozenList([
        IssueKey(HERE, IssueId("712"))
    ])
    text = body_text(observed)
    assert "example only" in text
    assert "schema = 1" not in text
    assert [(item.done, item.text) for item in issue.checklist] == [
        (False, "inspect")
    ]


def test_a_footer_relation_names_another_project_s_issue_by_its_project_and_id() -> (
    None
):
    body = "Read me\n\n```project-data\nschema = 1\n[relations]\nparent = { project = 'hyn162', id = '0trfecpc' }\n```"
    issue = editable(read(record(body)))
    assert issue.links.get("parent") == FrozenList([
        IssueKey(REMOTE, IssueId("0trfecpc"))
    ])


def test_invalid_footer_data_is_visible() -> None:
    for data in (
        "schema=2",
        "malformed toml",
        "schema=1\n[fields]\npriority='high'",
        "schema=1\n[fields]\nbranch=true",
        "schema=1\n[fields]\nbranch=5",
        "schema=1\n[fields]\nbranch=1.5",
        "schema=1\n[fields]\nbranch={ a = 'b' }",
        "schema=1\n[fields]\nbranch=['a', 5]",
        "schema=1\n[fields]\nmethod='prototype'",
        "schema=1\n[fields]\nunknown='word'",
        "schema=1\n[relations]\nunknown='123'",
        "schema=1\n[relations]\nchildren='123'",
        "schema=1\nunexpected=1",
        "[fields]\nbranch='x'",
    ):
        body = f"Read me\n\n```project-data\n{data}\n```"
        observed = read(record(body))
        match observed.state:
            case Invalid(unreadable):
                assert (unreadable.body or "").rstrip() == "Read me", data
                assert str(unreadable.id) == "42"
            case _:
                raise AssertionError(data)
        assert errors(observed), data


def test_the_findings_name_what_is_wrong_with_the_footer() -> None:
    def messages(data: str) -> list[str]:
        body = f"Read me\n\n```project-data\n{data}\n```"
        return errors(read(record(body)))

    assert messages("schema=2") == ["unsupported project-data schema 2"]
    assert messages("schema=1\n[fields]\nunknown='word'") == [
        'field "unknown" has no project-data mapping'
    ]
    assert messages("schema=1\n[relations]\nunknown='123'") == [
        'no relation is called "unknown"'
    ]
    assert messages("schema=1\n[relations]\nparent=''") == [
        'relation "parent": "" is no issue ID of 000071'
    ]
    assert messages("schema=1\n[fields]\nbranch=5") == [
        'field "branch": invalid type: integer `5`, expected text, a list of text, true or false, or a time'
    ]
    assert messages("schema=1\n[fields]\nbranch=['a', 5]") == [
        'field "branch": invalid type: integer `5`, expected a string'
    ]


def test_a_reserved_block_must_be_single_closed_and_final() -> None:
    for tail in (
        "```project-data\nschema=1",
        "```project-data\nschema=1\n```\nHuman text afterward",
        "```project-data\nschema=1\n```\n```project-data\nschema=1\n```",
    ):
        observation = read(record(f"Read me\n\n{tail}"))
        match observation.state:
            case Invalid(problem):
                assert "Read me" in (problem.body or ""), tail
            case _:
                raise AssertionError(tail)


def test_a_human_notes_heading_cannot_supply_approval_or_native_comments() -> (
    None
):
    body = "## Notes\n- 2026-11-25T06:00Z me stage build→land: signed off"
    observed = read(record(body))
    issue = editable(observed)
    assert issue.log == FrozenList()
    assert issue.notes == FrozenList()
    assert "signed off" in body_text(observed)


def test_fingerprints_follow_observed_fields_and_ignore_label_order() -> None:
    changed = with_native(record(), labels=FrozenList(["bug", "needs-review"]))
    original = read(changed).revision
    reversed_labels = with_native(
        changed, labels=FrozenList(["needs-review", "bug"])
    )
    assert read(reversed_labels).revision == original
    edited = with_native(
        changed, body=changed.native.body + "\nEdited in GitHub"
    )
    assert read(edited).revision != original


def test_footer_values_keep_declared_types() -> None:
    flow = flow_of(
        "[[field]]\nname='flagged'\ntype='bool'\n[[field]]\nname='users'\ntype='texts'\n[[field]]\nname='due'\ntype='time'\n"
    )
    body = "```project-data\nschema=1\noperation='anything'\n[fields]\nflagged=true\nusers=['one','two']\ndue=2026-01-01T12:20:40Z\n```"
    issue = editable(read(record(body), flow=flow))
    assert issue.fields.get("flagged") == Bool(flag=True)
    assert list(issue_texts(issue, "users")) == ["one", "two"]
    assert issue_text(issue, "due") == "2026-01-01T12:20:40Z"
    assert not issue.body


def test_metadata_edges_require_issue_ids_and_declared_cardinality() -> None:
    for value in (
        "''",
        "42",
        "['42', '43']",
        "['42']",
        "'team42/7'",
        "'0tm7aaaa'",
        "5",
        "{ id = 7 }",
        "{ id = '7', extra = 'x' }",
        "{ id = '7', project = 'not a project' }",
        "{ id = '7', project = 5 }",
    ):
        body = f"```project-data\nschema=1\n[relations]\nparent={value}\n```"
        assert isinstance(read(record(body)).state, Invalid), value


def test_creation_time_keeps_native_subseconds_in_the_declared_field() -> None:
    changed = replace(record(), created=UnixMillis(1090))
    issue = editable(read(changed))
    assert issue.created == UnixMillis(1090)
    assert issue_text(issue, "created") == "1970-01-01T00:00:01.090Z"


def test_a_native_parent_and_a_different_footer_parent_conflict() -> None:
    changed = replace(
        record(
            "Read me\n\n```project-data\nschema = 1\n[relations]\nparent = '4'\n```"
        ),
        parent=Here(3),
    )
    assert isinstance(read(changed).state, Invalid)
    same = replace(
        changed,
        native=replace(
            changed.native,
            body="Read me\n\n```project-data\nschema = 1\n[relations]\nparent = '3'\n```",
        ),
    )
    issue = editable(read(same))
    assert issue.links.get("parent") == FrozenList([
        IssueKey(HERE, IssueId("3"))
    ])


def test_native_blockers_are_links_and_unread_dependencies_read_as_empty() -> (
    None
):
    blocked = replace(record(), blocked_by=FrozenList([Here(8), Here(9)]))
    issue = editable(read(blocked))
    assert issue.links.get("blocked_by") == FrozenList([
        IssueKey(HERE, IssueId("8")),
        IssueKey(HERE, IssueId("9")),
    ])
    unread = replace(record(), blocked_by=None)
    assert editable(read(unread)).links.get("blocked_by") is None


def test_a_native_edge_in_a_repository_no_project_tracks_is_a_warning() -> None:
    repository = repository_parse("owner/untracked")
    assert isinstance(repository, Repository)
    changed = replace(record(), parent=Elsewhere(repository, 5))
    observed = read(changed)
    assert editable(observed).links.get("parent") is None
    assert [finding.message for finding in observed.findings] == [
        'relation "parent" names owner/untracked#5, in a repository no project tracks'
    ]


def test_the_links_follow_relation_names_and_a_repeated_footer_target_is_kept_once() -> (
    None
):
    body = "```project-data\nschema=1\n[relations]\nblocked_by=['3', '3', '2']\n```"
    changed = replace(record(body), blocked_by=FrozenList([Here(2)]))
    issue = editable(read(changed))
    assert issue.links.get("blocked_by") == FrozenList([
        IssueKey(HERE, IssueId("2")),
        IssueKey(HERE, IssueId("3")),
    ])


def test_a_board_move_not_in_the_log_becomes_a_log_entry() -> None:
    flow = flow_of()
    observation = read(
        with_native(record(), held=FrozenOrderedDict({"Status": "ready"}))
    )
    posted = FrozenList[Posted]()
    updated, moved = logged(observation, posted, flow, "2026-01-01T00:00Z")
    assert moved == Entry(
        "2026-01-01T00:00Z",
        "github",
        Status("open", "ready"),
        "GitHub set the board's Status",
    )
    assert editable(updated).log == FrozenList([moved])


def test_a_status_equal_to_the_last_logged_one_is_not_a_move() -> None:
    flow = flow_of()
    observation = read(record())
    updated, moved = logged(observation, FrozenList(), flow, "now")
    assert moved is None
    assert editable(updated).log == FrozenList()
    assert moved_by_github(flow, editable(observation), "now") is None


def test_without_a_status_time_the_log_and_notes_are_read_and_nothing_moves() -> (
    None
):
    flow = flow_of()
    observation = read(
        with_native(record(), held=FrozenOrderedDict({"Status": "ready"}))
    )
    posted = FrozenList([
        Posted("1", "someone", UnixMillis(5), "a remark"),
        Posted(
            "2",
            "home",
            UnixMillis(6),
            "<!-- conductor-log\n\n-->\n2026-01-01T00:00Z me status open→ready: moved\n",
        ),
    ])
    updated, moved = logged(observation, posted, flow, None)
    assert moved is None
    issue = editable(updated)
    assert [note.text for note in issue.notes] == ["a remark"]
    assert [entry.event for entry in issue.log] == [Status("open", "ready")]
    again, repeated = logged(observation, posted, flow, "later")
    assert repeated is None
    assert editable(again).log == issue.log


def test_an_unreadable_issue_takes_no_log() -> None:
    flow = flow_of()
    broken = read(
        with_native(record(), held=FrozenOrderedDict({"Status": "someday"}))
    )
    updated, moved = logged(broken, FrozenList(), flow, "now")
    assert updated == broken
    assert moved is None


def test_the_authority_is_the_public_api() -> None:
    assert AUTHORITY == "https://api.github.com"


def project_of(options: str = "", *, tracker: bool = True) -> Project:
    return Project(
        HERE,
        "home",
        "Home",
        ROOT,
        backends=Backends(
            tracker=Selection("github", "owner/repo", None, options)
            if tracker
            else None
        ),
    )


def snapshot_of(project: Project) -> Snapshot:
    return Snapshot(
        flow_of(),
        Listing(FrozenList([project])),
        FrozenList(),
        FrozenList(),
        Graph(),
        Ids(),
        FrozenOrderedSet(),
    )


def test_a_project_with_a_github_tracker_is_selected_with_its_mapping() -> None:
    snapshot = snapshot_of(project_of())
    chosen = selected(snapshot, "home")
    assert not isinstance(chosen, Refused)
    assert isinstance(chosen.tracker, TrackerMapping)
    assert chosen.tracker.selection.resource == "owner/repo"
    assert chosen.tracker.mapping.project == HERE


def test_selection_by_project_id_and_a_project_without_a_tracker() -> None:
    snapshot = snapshot_of(project_of(tracker=False))
    chosen = selected(snapshot, str(HERE))
    assert not isinstance(chosen, Refused)
    assert chosen.tracker is None
    assert chosen.project.name == "home"


def test_selecting_an_unknown_project_names_it_or_the_listing_problem() -> None:
    snapshot = snapshot_of(project_of())
    assert selected(snapshot, "nope") == Refused('unknown project "nope"')
    problem = replace(
        snapshot,
        listing=Listing(FrozenList(), FrozenList(["home.toml: broken"])),
    )
    assert selected(problem, "nope") == Refused("home.toml: broken")


def test_a_tracker_with_bad_options_refuses_selection() -> None:
    snapshot = snapshot_of(
        project_of(
            "[defaults]\nopen='nowhere'\ncompleted='done'\nnot_planned='dropped'\nclosed='done'"
        )
    )
    chosen = selected(snapshot, "home")
    assert isinstance(chosen, Refused)
    assert chosen.reason == 'default open: no status is called "nowhere"'


def test_a_refused_flow_refuses_a_github_selection() -> None:
    snapshot = replace(snapshot_of(project_of()), flow=Refused("no flow"))
    assert selected(snapshot, "home") == Refused("no flow")
    plain = replace(snapshot_of(project_of(tracker=False)), flow=Refused("x"))
    assert not isinstance(selected(plain, "home"), Refused)


def test_a_project_with_invalid_backends_refuses_selection() -> None:
    broken = replace(
        project_of(), backends=Backends(tracker=Selection("github", " "))
    )
    chosen = selected(snapshot_of(broken), "home")
    assert chosen == Refused("invalid backend configuration")
