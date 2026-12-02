from dataclasses import dataclass
from pathlib import Path
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList, FrozenOrderedDict

from home.core.backend.root import CredentialRef, Selection
from home.core.flow.root import load
from home.core.flow.vocabulary import Flow
from home.core.github.access import AccessError, Repository, TokenKind
from home.core.github.board import (
    Held,
    StatusField,
    StatusOption,
    View,
    Workflow,
)
from home.core.ids import ProjectId
from home.core.issue.comment import SendRejected, SendUnknown
from home.core.issue.tracking import ReadFailure
from home.shell.credentials import HostCredentials
from home.shell.github import board
from home.shell.github.board import Items, Made, OwnerAndRepository
from home.shell.github.client import Client, Response
from tests.fake_transport import FakeTransport, reply

FLOW_TEXT = (
    Path(__file__).parent.parent / "rust/crates/home/src/flow/test-flow.toml"
).read_text()

WORK = Repository("owner", "work")

PROJECT = ProjectId("7w85je")

URL = "https://github.com/users/owner/projects/3"

NOBODY = FrozenOrderedDict[str, Response | AccessError]()


@dataclass(frozen=True, slots=True)
class Scripted:
    rest: FakeTransport
    graphql_replies: FrozenOrderedDict[str, Response | AccessError]

    def request(
        self,
        method: str,
        route: str,
        query: Mapping[str, str],
        body: str | None,
    ) -> Response | AccessError:
        return self.rest.request(method, route, query, body)

    def graphql(self, payload: str) -> Response | AccessError:
        return next(
            (
                answer
                for needle, answer in self.graphql_replies.items()
                if needle in payload
            ),
            AccessError.REQUEST_FAILED,
        )


def _client(
    graphql_replies: Mapping[str, Response | AccessError],
    rest: Mapping[str, Response | AccessError] = NOBODY,
) -> Client:
    return Client(
        WORK,
        Scripted(
            FakeTransport(rest), FrozenOrderedDict(graphql_replies.items())
        ),
        TokenKind.CLASSIC,
    )


def _flow() -> Flow:
    loaded = load(FLOW_TEXT)
    assert isinstance(loaded, Flow)
    return loaded


def _data(text: str) -> Response:
    return reply(200, f'{{"data":{text}}}')


def _option_id(identifier: str) -> str:
    return f'"id":"{identifier}",' if identifier else ""


def _options(*named: tuple[str, str]) -> str:
    return ",".join(
        f'{{"id":"{identifier}","name":"{name}","color":"GRAY","description":"d"}}'
        for identifier, name in named
    )


def test_a_board_view_names_its_url_fields_and_workflows() -> None:
    view = _data(
        '{"node":{"url":"'
        + URL
        + '","fields":{"nodes":[{},{"id":"F1","name":"Status","options":['
        + _options(("o1", "Open"), ("o2", "Done"))
        + ']},{"id":"F2","name":"Stage","options":[]},{"name":"Priority"}]},'
        + '"workflows":{"nodes":[{"name":"Item reopened","enabled":true}]}}}'
    )
    assert board.board(_client({"query($board": view}), "B1") == View(
        URL,
        StatusField(
            "F1",
            FrozenList((
                StatusOption("o1", "Open", "GRAY", "d"),
                StatusOption("o2", "Done", "GRAY", "d"),
            )),
        ),
        StatusField("F2", FrozenList()),
        None,
        FrozenList((Workflow("Item reopened", enabled=True),)),
    )


def test_a_board_that_cannot_be_viewed_is_unavailable_or_the_classified_error() -> (
    None
):
    assert (
        board.board(_client({"query($board": _data('{"node":null}')}), "B1")
        is AccessError.REPOSITORY_UNAVAILABLE
    )
    assert (
        board.board(
            _client({
                "query($board": reply(200, '{"errors":[{"type":"FORBIDDEN"}]}')
            }),
            "B1",
        )
        is AccessError.PERMISSION_DENIED
    )
    assert board.board(_client({}), "B1") is AccessError.REQUEST_FAILED


def test_a_new_board_comes_back_with_its_id_and_url() -> None:
    made = _data(
        '{"createProjectV2":{"projectV2":{"id":"PVT_1","url":"' + URL + '"}}}'
    )
    client = _client({"createProjectV2(": made})
    assert board.create_board(client, "U_owner", "R_work", "Work") == Made(
        id="PVT_1", url=URL
    )
    assert (
        board.create_board(_client({}), "U_owner", "R_work", "Work")
        is AccessError.REQUEST_FAILED
    )


def test_status_options_go_back_with_the_ids_the_board_already_has() -> None:
    options = FrozenList((
        StatusOption("o1", "Open", "GRAY", "d"),
        StatusOption(None, "Fresh", "BLUE", ""),
    ))
    sent = _client({
        '"options":[{"id":"o1","name":"Open","color":"GRAY","description":"d"},{"name":"Fresh","color":"BLUE","description":""}]': _data(
            '{"updateProjectV2Field":{"projectV2Field":{"id":"F1"}}}'
        )
    })
    assert board.set_status_options(sent, "F1", options) is None
    assert (
        board.set_status_options(_client({}), "F1", options)
        is AccessError.REQUEST_FAILED
    )


def test_a_new_field_is_created_with_its_options() -> None:
    options = FrozenList((StatusOption(None, "shape", "GRAY", ""),))
    sent = _client({
        '"name":"Stage","options":[{"name":"shape"': _data(
            '{"createProjectV2Field":{"projectV2Field":{"id":"F9"}}}'
        )
    })
    assert board.create_field(sent, "B1", "Stage", options) is None
    assert (
        board.create_field(_client({}), "B1", "Stage", options)
        is AccessError.REQUEST_FAILED
    )


def test_issue_types_are_the_names_of_the_repositorys_types() -> None:
    types = _data(
        '{"repository":{"issueTypes":{"nodes":[{"name":"Bug"},{"name":"Task"}]}}}'
    )
    assert board.issue_types(_client({"issueTypes": types})) == FrozenList((
        "Bug",
        "Task",
    ))
    assert (
        board.issue_types(_client({"issueTypes": _data('{"repository":null}')}))
        is AccessError.REPOSITORY_UNAVAILABLE
    )
    assert board.issue_types(_client({})) is AccessError.REQUEST_FAILED


def _added(first: int, count: int) -> Response:
    items = ",".join(
        f'"i{at}":{{"item":{{"id":"PVTI_{first + at}"}}}}'
        for at in range(count)
    )
    return _data("{" + items + "}")


def test_items_are_added_ten_to_a_request_and_come_back_in_order() -> None:
    content = FrozenList(f"I_{at}" for at in range(25))
    client = _client({
        '"c0":"I_0"': _added(0, 10),
        '"c0":"I_10"': _added(10, 10),
        '"c0":"I_20"': _added(20, 5),
    })
    assert board.add_items(client, "B1", content) == FrozenList(
        f"PVTI_{at}" for at in range(25)
    )
    assert board.add_items(client, "B1", FrozenList()) == FrozenList()


def test_items_that_are_not_all_added_fail_the_request() -> None:
    short = _client({'"c0":"I_0"': _added(0, 1)})
    assert (
        board.add_items(short, "B1", FrozenList(("I_0", "I_1")))
        is AccessError.REQUEST_FAILED
    )
    assert (
        board.add_items(_client({}), "B1", FrozenList(("I_0",)))
        is AccessError.REQUEST_FAILED
    )


def test_the_repository_and_its_owner_are_named_by_node_id() -> None:
    meta = '{"full_name":"Owner/Work","node_id":"R_work","owner":{"node_id":"U_owner"}}'
    found = _client({}, {"GET /repos/owner/work": reply(200, meta)})
    assert board.node_ids(found) == OwnerAndRepository("U_owner", "R_work")


def test_a_repository_without_node_ids_or_another_name_is_unavailable() -> None:
    for text in (
        '{"full_name":"owner/other","node_id":"R","owner":{"node_id":"U"}}',
        '{"full_name":"owner/work","owner":{"node_id":"U"}}',
        '{"full_name":"owner/work","node_id":"R"}',
        '{"full_name":"owner/work","node_id":"R","owner":{}}',
        "{}",
    ):
        client = _client({}, {"GET /repos/owner/work": reply(200, text)})
        assert board.node_ids(client) is AccessError.REPOSITORY_UNAVAILABLE
    assert (
        board.node_ids(_client({}, {"GET /repos/owner/work": reply(200, "[")}))
        is AccessError.REQUEST_FAILED
    )
    assert board.node_ids(_client({})) is AccessError.REPOSITORY_UNAVAILABLE


def _listed(count: int, first: int) -> Response:
    issues = ",".join(f'{{"node_id":"I_{first + at}"}}' for at in range(count))
    return reply(200, f"[{issues}]")


def test_open_issues_skip_pull_requests_and_follow_full_pages() -> None:
    full = reply(
        200,
        '[{"node_id":"PR_0","pull_request":{"url":"x"}},'
        + ",".join(f'{{"node_id":"I_{at}"}}' for at in range(1, 100))
        + "]",
    )
    client = _client(
        {},
        {
            "GET /repos/owner/work/issues#1": full,
            "GET /repos/owner/work/issues#2": _listed(1, 100),
        },
    )
    assert board.open_issues(client) == FrozenList(
        f"I_{at}" for at in range(1, 101)
    )


def test_open_issues_fail_with_the_error_of_the_page_that_failed() -> None:
    assert board.open_issues(_client({})) is AccessError.REPOSITORY_UNAVAILABLE
    bad = _client({}, {"GET /repos/owner/work/issues#1": reply(200, "{}")})
    assert board.open_issues(bad) is AccessError.REQUEST_FAILED


def _holding(nodes: str) -> Response:
    return _data('{"nodes":[' + nodes + "]}")


def _on_boards(items: str) -> str:
    return '{"projectItems":{"nodes":[' + items + "]}}"


def test_the_values_an_issue_holds_come_from_its_item_on_this_board() -> None:
    other = '{"project":{"id":"PVT_other"},"fieldValues":{"nodes":[{"name":"elsewhere","field":{"name":"Stage"}}]}}'
    ours = '{"project":{"id":"PVT_work"},"fieldValues":{"nodes":[{"name":"Ready","updatedAt":"2026-01-02T03:04:05Z","field":{"name":"Status"}},{"name":"build","field":{"name":"Stage"}},{}]}}'
    items = Items(
        _client({"projectItems": _holding(_on_boards(f"{other},{ours}"))}),
        "PVT_work",
    )
    assert board.held_on_board(
        items, FrozenList(("I_1",)), _flow(), PROJECT
    ) == FrozenList((
        Held(
            FrozenOrderedDict([("Stage", "build"), ("Status", "ready")]),
            "2026-01-02T03:04:05Z",
        ),
    ))


def test_an_issue_that_is_not_on_the_board_or_not_an_issue_holds_nothing() -> (
    None
):
    nodes = f"{_on_boards('')},null,{{}}"
    items = Items(_client({"projectItems": _holding(nodes)}), "PVT_work")
    assert board.held_on_board(
        items, FrozenList(("I_1", "PR_2", "X")), _flow(), PROJECT
    ) == FrozenList((Held(), Held(), Held()))


def test_holding_reads_nothing_for_no_issues_and_fails_with_the_read_failure() -> (
    None
):
    items = Items(_client({"projectItems": _holding("{}")}), "PVT_work")
    assert (
        board.held_on_board(items, FrozenList(), _flow(), PROJECT)
        == FrozenList()
    )
    assert (
        board.held_on_board(items, FrozenList(("I_1", "I_2")), _flow(), PROJECT)
        is ReadFailure.INVALID_RESPONSE
    )
    broken = Items(_client({}), "PVT_work")
    assert (
        board.held_on_board(broken, FrozenList(("I_1",)), _flow(), PROJECT)
        is ReadFailure.UNAVAILABLE
    )


def _found(
    item: str | None, options: Sequence[tuple[str, str]], *, field: bool = True
) -> Response:
    held = ",".join(
        f'{{{_option_id(identifier)}"name":"{name}","color":"GRAY","description":""}}'
        for identifier, name in options
    )
    nodes = (
        f'{{"id":"{item}","project":{{"id":"PVT_work"}}}}'
        if item is not None
        else ""
    )
    selected = f'{{"id":"F_stage","options":[{held}]}}' if field else "null"
    return _data(
        '{"repository":{"issue":{"id":"I_node","projectItems":{"nodes":['
        + nodes
        + ']}}},"node":{"field":'
        + selected
        + "}}"
    )


STAGES = (("s1", "shape"), ("s2", "spec"))

SET_REPLY = _data(
    '{"updateProjectV2ItemFieldValue":{"projectV2Item":{"id":"PVTI_item"}}}'
)

SET_NEEDLE = '"item":"PVTI_item","field":"F_stage","option":"s2"'


def _items(*replies: tuple[str, Response]) -> Items:
    return Items(_client(dict(replies)), "PVT_work")


def test_a_field_is_set_on_the_issues_item_on_the_board() -> None:
    items = _items(
        (SET_NEEDLE, SET_REPLY), ("issue(number", _found("PVTI_item", STAGES))
    )
    assert board.set_field(items, 7, "Stage", "Spec") is None


def test_an_issue_off_the_board_is_added_before_its_field_is_set() -> None:
    items = _items(
        (SET_NEEDLE, SET_REPLY),
        ('"c0":"I_node"', _added_item()),
        ("issue(number", _found(None, STAGES)),
    )
    assert board.set_field(items, 7, "Stage", "spec") is None


def _added_item() -> Response:
    return _data('{"i0":{"item":{"id":"PVTI_item"}}}')


def test_a_field_set_names_what_is_missing_or_refused() -> None:
    gone = _data('{"repository":{"issue":null},"node":null}')
    assert board.set_field(
        _items(("issue(number", gone)), 7, "Stage", "spec"
    ) == SendRejected(ReadFailure.DELETED)
    assert board.set_field(
        _items(("issue(number", _found("PVTI_item", STAGES, field=False))),
        7,
        "Stage",
        "spec",
    ) == SendRejected(ReadFailure.INVALID_CONFIGURATION)
    assert board.set_field(
        _items(("issue(number", _found("PVTI_item", STAGES))),
        7,
        "Stage",
        "unknown",
    ) == SendRejected(ReadFailure.INVALID_CONFIGURATION)
    assert board.set_field(
        _items(("issue(number", _found("PVTI_item", (("", "spec"),)))),
        7,
        "Stage",
        "spec",
    ) == SendRejected(ReadFailure.INVALID_CONFIGURATION)


def test_a_field_set_that_cannot_be_sent_is_unknown_or_the_rejection() -> None:
    assert board.set_field(_items(), 7, "Stage", "spec") == SendUnknown()
    forbidden = reply(200, '{"errors":[{"type":"FORBIDDEN"}]}')
    assert board.set_field(
        _items(("issue(number", forbidden)), 7, "Stage", "spec"
    ) == SendRejected(ReadFailure.PERMISSION_DENIED)
    assert (
        board.set_field(
            _items(("issue(number", _found("PVTI_item", STAGES))),
            7,
            "Stage",
            "spec",
        )
        == SendUnknown()
    )
    assert board.set_field(
        _items(
            (SET_NEEDLE, forbidden),
            ("issue(number", _found("PVTI_item", STAGES)),
        ),
        7,
        "Stage",
        "spec",
    ) == SendRejected(ReadFailure.PERMISSION_DENIED)
    assert (
        board.set_field(
            _items(("issue(number", _found(None, STAGES))), 7, "Stage", "spec"
        )
        == SendUnknown()
    )
    assert board.set_field(
        _items(
            ('"c0":"I_node"', reply(200, '{"errors":[{"type":"NOT_FOUND"}]}')),
            ("issue(number", _found(None, STAGES)),
        ),
        7,
        "Stage",
        "spec",
    ) == SendRejected(ReadFailure.UNAVAILABLE)


STORE = """
["fleet/github-boards-owner"]
account = "Owner"
["fleet/github-boards-owner".source]
kind = "classic"
token = "board-token"
"""

NOW = 1_800_000_000


def _selection(board_id: str | None, resource: str = "owner/work") -> Selection:
    return Selection(
        "github", resource, CredentialRef("host/work"), "", board_id
    )


def _line(
    data: Path, board_id: str | None, resource: str = "owner/work"
) -> tuple[str, bool]:
    return board.access_line(
        HostCredentials(data, NOW), "work", _selection(board_id, resource)
    )


def test_access_says_a_project_has_no_board_yet_without_asking_github(
    tmp_path: Path,
) -> None:
    path = tmp_path / "project-credentials.toml"
    _ = path.write_text(STORE, "utf-8")
    path.chmod(0o600)
    assert _line(tmp_path, None) == (
        "board: none yet; `home project board work` creates it\n",
        False,
    )


def test_access_names_why_a_board_cannot_be_reached(tmp_path: Path) -> None:
    assert _line(tmp_path, "PVT_1") == (
        "board: host credential is missing\n",
        True,
    )
    path = tmp_path / "project-credentials.toml"
    _ = path.write_text(STORE, "utf-8")
    path.chmod(0o600)
    _ = path.write_text(STORE.replace("Owner", "someone"), "utf-8")
    assert _line(tmp_path, "PVT_1") == ("board: permission denied\n", True)
    assert _line(tmp_path, "PVT_1", "no-slash") == (
        "board: invalid credential or repository configuration\n",
        True,
    )
