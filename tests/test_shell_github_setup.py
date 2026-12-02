from dataclasses import replace
lazy from collections.abc import Mapping, Sequence
lazy from pathlib import Path

from ordered import FrozenList
from pydantic import BaseModel, JsonValue, TypeAdapter

from home.core.configuration import Configuration as HomeConfiguration
from home.core.configuration import read
from home.core.flow.vocabulary import Flow
from home.core.github.configuration import Configuration, load
from home.core.github.mapping.root import Selected, TrackerMapping
from home.core.project import listed
from home.core.refusal import Refused
from home.shell.credentials import HostCredentials
from home.shell.github import setup
from tests.github_mapping import FLOW_PATH
from tests.local_github import Seen, received
from tests.scripted_server import Exchange, serving

NOW = 1_800_000_000

OPEN = "/repos/owner/work/issues?state=open&per_page=100&page=1"

URL = "https://github.com/users/owner/projects/3"

CREDENTIALS = """
["host/work"]
repository = "owner/work"
write_issues = true
["host/work".source]
kind = "fine_grained"
token = "issues-fixture"

["fleet/github-boards-owner"]
account = "owner"
["fleet/github-boards-owner".source]
kind = "classic"
token = "boards-fixture"
"""

REPOSITORY = '{"id":7,"node_id":"R_work","name":"work","full_name":"owner/work","private":true,"default_branch":"main","owner":{"login":"owner","node_id":"U_owner"}}'

ACKNOWLEDGED = '{"data":{"updateProjectV2Field":{"projectV2Field":{"id":"PVTSSF_status"}}}}'

CREATED_FIELD = (
    '{"data":{"createProjectV2Field":{"projectV2Field":{"id":"PVTSSF_new"}}}}'
)

OPEN_ISSUES = '[{"node_id":"I_one"},{"node_id":"PR_two","pull_request":{"url":"x"}},{"node_id":"I_three"}]'

ADDED = '{"data":{"i0":{"item":{"id":"PVTI_1"}},"i1":{"item":{"id":"PVTI_3"}}}}'

PROBE = "/repos/owner/work/issues?per_page=1"

TWO_WORKFLOWS_OFF = '[{"name":"Auto-add to project","enabled":true},{"name":"Item closed","enabled":true}]'

ISSUE_TYPES = "issueTypes"


class Sent(BaseModel, frozen=True):
    variables: Mapping[str, JsonValue] = {}


SENT = TypeAdapter(Sent)


def _variables(arrived: Sequence[Seen]) -> Sequence[Mapping[str, JsonValue]]:
    return [
        SENT.validate_json(seen.body).variables
        for seen in arrived
        if seen.path == "/graphql"
    ]


def _graphql(needle: str, reply: str) -> Exchange:
    return Exchange("POST", "/graphql", reply, "Bearer boards-fixture", needle)


def _rest(path: str, reply: str) -> Exchange:
    return Exchange("GET", path, reply, "Bearer issues-fixture")


def _types(*names: str) -> Exchange:
    nodes = ",".join(f'{{"name":"{name}"}}' for name in names)
    return Exchange(
        "POST",
        "/graphql",
        '{"data":{"repository":{"issueTypes":{"nodes":[' + nodes + "]}}}}",
        "Bearer issues-fixture",
        ISSUE_TYPES,
    )


def _view(options: str, workflows: str, *, status: bool = True) -> str:
    field = (
        '{"id":"PVTSSF_status","name":"Status","options":' + options + "}"
        if status
        else "{}"
    )
    return (
        '{"data":{"node":{"url":"'
        + URL
        + '","fields":{"nodes":['
        + field
        + ']},"workflows":{"nodes":'
        + workflows
        + "}}}}"
    )


def _option(
    identifier: str | None, name: str, colour: str, description: str
) -> Mapping[str, JsonValue]:
    kept = {"id": identifier} if identifier is not None else {}
    return {**kept, "name": name, "color": colour, "description": description}


def _gray(name: str) -> Mapping[str, JsonValue]:
    return _option(None, name, "GRAY", "")


def _host(
    tmp_path: Path, endpoint: str, credentials: str = CREDENTIALS
) -> HostCredentials:
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    store = data / "project-credentials.toml"
    _ = store.write_text(credentials)
    store.chmod(0o600)
    return HostCredentials(data, NOW, endpoint)


def _tracker_text(board: str = "") -> str:
    return f'[projects.7w85je.backends.tracker]\nadapter = "github"\nresource = "owner/work"\ncredential = "host/work"\n{board}'


def _home(tmp_path: Path, tracker: str, statuses: str = "") -> Path:
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    _ = (root / "home.toml").write_text(
        f'{FLOW_PATH.read_text()}\n[projects.7w85je]\nname = "work"\ntitle = "Work board"\nroot = "e22b7f7b2976650400965d4147ba771675f96076"\n\n{tracker}{statuses}'
    )
    return root


def _selected(root: Path) -> Selected:
    configured = read(HomeConfiguration((root / "home.toml").read_text()))
    flow = configured.flow
    assert isinstance(flow, Flow)
    project = next(iter(configured.projects.projects))
    selection = project.backends.tracker
    assert selection is not None
    mapping = load("", flow, project.key)
    assert isinstance(mapping, Configuration)
    return Selected(project, TrackerMapping(selection, flow, mapping))


def _recorded_board(root: Path) -> str | None:
    project = next(iter(listed((root / "home.toml").read_text()).projects))
    tracker = project.backends.tracker
    return tracker.board if tracker is not None else None


def _fresh_board() -> FrozenList[Exchange]:
    fresh = '[{"id":"f75ad846","name":"Todo","color":"GREEN","description":""},{"id":"47fc9ee4","name":"In Progress","color":"YELLOW","description":""},{"id":"98236657","name":"Done","color":"PURPLE","description":""}]'
    created = (
        '{"data":{"createProjectV2":{"projectV2":{"id":"PVT_new","url":"'
        + URL
        + '"}}}}'
    )
    return FrozenList((
        _rest("/repos/owner/work", REPOSITORY),
        _graphql("createProjectV2(", created),
        _graphql(
            "workflows(first",
            _view(fresh, '[{"name":"Item closed","enabled":true}]'),
        ),
        _graphql("updateProjectV2Field", ACKNOWLEDGED),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _rest(OPEN, OPEN_ISSUES),
        _graphql("addProjectV2ItemById", ADDED),
    ))


def test_a_tracker_written_as_an_inline_table_gets_the_new_boards_id(
    tmp_path: Path,
) -> None:
    root = _home(
        tmp_path,
        '[projects.7w85je.backends]\ntracker = { adapter = "github", resource = "owner/work", credential = "host/work" }\n',
    )
    with serving(_fresh_board()) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert isinstance(said, tuple)
    _, code = said
    assert code == 0
    assert _recorded_board(root) == "PVT_new"


def test_a_project_without_a_board_gets_one_named_after_its_title_with_its_statuses_and_its_id_in_home_toml(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    with serving(_fresh_board()) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
        arrived = received(listening)
    sent = _variables(arrived)
    assert isinstance(said, tuple)
    report, code = said
    assert code == 0
    created, viewed, status, *rest = sent
    stage, priority, added = rest
    assert created == {
        "owner": "U_owner",
        "repository": "R_work",
        "title": "Work board",
    }
    assert viewed == {"board": "PVT_new"}
    assert status == {
        "field": "PVTSSF_status",
        "options": [
            _option(None, "open", "GRAY", "idle"),
            _option(None, "ready", "BLUE", "startable"),
            _option(None, "active", "YELLOW", "active"),
            _option(None, "review", "PURPLE", "review"),
            _option("98236657", "done", "GREEN", ""),
            _option(None, "dropped", "GRAY", "dropped"),
        ],
    }
    stages = ("intake", "shape", "spec", "slice", "build", "review", "land")
    assert stage == {
        "board": "PVT_new",
        "name": "Stage",
        "options": [_gray(name) for name in stages],
    }
    assert priority == {
        "board": "PVT_new",
        "name": "Priority",
        "options": [
            _gray(name) for name in ("low", "normal", "high", "urgent")
        ],
    }
    assert added == {"board": "PVT_new", "c0": "I_one", "c1": "I_three"}
    assert (
        "Stage options: intake, shape, spec, slice, build, review, land"
        in report
    )
    assert "added 2 open issues" in report
    assert (
        f"board workflow Item reopened is off; turn it on at {URL}/workflows"
        in report
    )
    assert "created board PVT_new and wrote its id to home.toml" in report
    assert _recorded_board(root) == "PVT_new"


def test_after_a_status_is_added_the_sync_adds_its_option_and_sends_every_existing_option_back_with_its_id(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    before = (root / "home.toml").read_text()
    existing = '[{"id":"o1","name":"open","color":"GRAY","description":"idle"},{"id":"o3","name":"active","color":"YELLOW","description":"active"},{"id":"o4","name":"review","color":"PURPLE","description":"review"},{"id":"o5","name":"done","color":"GREEN","description":"terminal"},{"id":"o6","name":"dropped","color":"GRAY","description":"dropped"}]'
    with serving([
        _graphql("workflows(first", _view(existing, "[]")),
        _graphql("updateProjectV2Field", ACKNOWLEDGED),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _rest(OPEN, "[]"),
    ]) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
        _, status, *_ = _variables(received(listening))
    assert isinstance(said, tuple)
    report, _ = said
    assert status.get("options") == [
        _option("o1", "open", "GRAY", "idle"),
        _option(None, "ready", "BLUE", "startable"),
        _option("o3", "active", "YELLOW", "active"),
        _option("o4", "review", "PURPLE", "review"),
        _option("o5", "done", "GREEN", "terminal"),
        _option("o6", "dropped", "GRAY", "dropped"),
    ]
    assert (root / "home.toml").read_text() == before
    assert "created board" not in report


def test_a_project_whose_tracker_names_a_board_gets_no_new_board_and_keeps_its_option_ids(
    tmp_path: Path,
) -> None:
    statuses = "".join(
        f'\n[[projects.7w85je.status]]\nname = "{name}"\nrole = "{role}"\ncolour = "{colour}"\n'
        for name, role, colour in (
            ("backlog", "idle", "gray"),
            ("ready", "startable", "blue"),
            ("in-progress", "active", "yellow"),
            ("in-review", "review", "purple"),
            ("done", "terminal", "green"),
            ("not-planned", "dropped", "gray"),
        )
    )
    root = _home(tmp_path, _tracker_text('board = "PVT_adopted"\n'), statuses)
    existing = '[{"id":"7788d3c8","name":"Backlog","color":"GRAY","description":"Awaiting scope"},{"id":"72e8f45b","name":"Ready","color":"BLUE","description":"Scoped"},{"id":"63989969","name":"Blocked","color":"RED","description":"Blocked"},{"id":"c447b4f3","name":"In progress","color":"YELLOW","description":"Assigned"},{"id":"dddb676f","name":"In review","color":"PURPLE","description":"A PR"},{"id":"1810ab04","name":"Done","color":"GREEN","description":"Closed"}]'
    workflows = '[{"name":"Auto-add to project","enabled":true},{"name":"Item reopened","enabled":true}]'
    with serving([
        _graphql("workflows(first", _view(existing, workflows)),
        _graphql("updateProjectV2Field", ACKNOWLEDGED),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _graphql("createProjectV2Field(", CREATED_FIELD),
        _rest(OPEN, "[]"),
    ]) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
        viewed, status, *_ = _variables(received(listening))
    assert isinstance(said, tuple)
    report, _ = said
    assert viewed == {"board": "PVT_adopted"}
    assert status.get("options") == [
        _option("7788d3c8", "backlog", "GRAY", "Awaiting scope"),
        _option("72e8f45b", "ready", "BLUE", "Scoped"),
        _option("c447b4f3", "in-progress", "YELLOW", "Assigned"),
        _option("dddb676f", "in-review", "PURPLE", "A PR"),
        _option("1810ab04", "done", "GREEN", "Closed"),
        _option(None, "not-planned", "GRAY", "dropped"),
    ]
    assert "removed status options: Blocked" in report
    assert "board workflow" not in report


def test_a_missing_credential_refuses_the_board_set_up_and_names_the_step(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    host = HostCredentials(tmp_path / "empty", NOW)
    assert setup.board(root, _selected(root), host) == Refused(
        "issues: host credential is missing"
    )


def test_a_project_without_a_github_tracker_has_no_board_to_set_up(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    selected = replace(_selected(root), tracker=None)
    host = HostCredentials(tmp_path, NOW)
    assert setup.board(root, selected, host) == Refused(
        "work has no GitHub tracker"
    )


def test_a_board_without_a_status_field_is_refused_with_its_url(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    with serving([
        _graphql("workflows(first", _view("[]", "[]", status=False))
    ]) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert said == Refused(f"board {URL} has no Status field")


def test_a_board_that_cannot_be_viewed_is_refused_with_the_board_step(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    with serving([]) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert isinstance(said, Refused)
    assert said.reason.startswith("board: ")


def test_a_failure_to_create_the_board_is_refused_with_its_step(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    with serving([_rest("/repos/owner/work", REPOSITORY)]) as listening:
        said = setup.board(
            root, _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert isinstance(said, Refused)
    assert said.reason.startswith("creating the board: ")


def test_a_board_whose_item_reopened_workflow_is_off_makes_access_name_it_and_the_boards_url(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    with serving([
        _rest("/repos/owner/work", REPOSITORY),
        _rest(PROBE, "[]"),
        _graphql("workflows(first", _view("[]", TWO_WORKFLOWS_OFF)),
        _types("Task", "Spec", "Decision", "Review", "Bug"),
    ]) as listening:
        report, code = setup.access(
            _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert report == (
        f"issues: accessible\nboard: accessible at {URL}\nboard workflow Item reopened is off; turn it on at {URL}/workflows\nissue types: one per kind\n"
    )
    assert code == 0


def test_access_refuses_a_board_credential_bound_to_another_account(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    with serving([
        _rest("/repos/owner/work", REPOSITORY),
        _rest(PROBE, "[]"),
        _types("Task"),
    ]) as listening:
        host = _host(
            tmp_path,
            listening.endpoint,
            CREDENTIALS.replace('account = "owner"', 'account = "someone"'),
        )
        report, code = setup.access(_selected(root), host)
    assert report == (
        "issues: accessible\nboard: permission denied\nissue types: no type is named after the kinds spec, decision, review, bug; add them in the account's settings under Issue types\n"
    )
    assert code == 1


def test_access_to_a_tracker_without_a_board_reports_none_yet_and_skips_issue_types(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    with serving([
        _rest("/repos/owner/work", REPOSITORY),
        _rest(PROBE, "[]"),
    ]) as listening:
        report, code = setup.access(
            _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert report == (
        "issues: accessible\nboard: none yet; `home project board work` creates it\n"
    )
    assert code == 0


def test_access_to_a_failing_issue_type_listing_is_reported_and_fails(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text('board = "PVT_work"\n'))
    with serving([
        _rest("/repos/owner/work", REPOSITORY),
        _rest(PROBE, "[]"),
        _graphql("workflows(first", _view("[]", "[]")),
    ]) as listening:
        report, code = setup.access(
            _selected(root), _host(tmp_path, listening.endpoint)
        )
    assert report.endswith(
        "issue types: repository is unavailable or inaccessible\n"
    )
    assert code == 1


def test_access_without_a_tracker_says_no_service_is_selected(
    tmp_path: Path,
) -> None:
    root = _home(tmp_path, _tracker_text())
    selected = _selected(root)
    bare = replace(
        selected,
        project=replace(
            selected.project,
            backends=replace(selected.project.backends, tracker=None),
        ),
        tracker=None,
    )
    assert setup.access(bare, HostCredentials(tmp_path, NOW)) == (
        "no GitHub tracker or hosting service selected\n",
        0,
    )
