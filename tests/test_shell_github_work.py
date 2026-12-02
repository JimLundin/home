import json
lazy from collections.abc import Mapping, Sequence

from home.core.github.access import AccessError, Repository
from home.core.issue_ids import IssueId
from home.core.refusal import Refused
from home.shell.github import work
from home.shell.github.client import Client, Response
from tests.fake_transport import reply
from tests.scripted_transport import ScriptedTransport, scripted

WORK = Repository("owner", "work")

ASSIGNEES = "POST /repos/owner/work/issues/146/assignees"

ISSUE = IssueId("146")


def _client(
    script: Mapping[str, Sequence[Response | AccessError]],
) -> tuple[Client, ScriptedTransport]:
    transport = scripted(script)
    return Client(WORK, transport, writes=True), transport


def _data(body: object) -> Response:
    return reply(200, json.dumps({"data": body}))


def _head() -> Response:
    return _data({
        "repository": {
            "id": "R_1",
            "defaultBranchRef": {"target": {"oid": "abc"}},
        }
    })


def test_users_are_assigned_by_name() -> None:
    client, transport = _client({ASSIGNEES: [reply(201, "{}")]})
    assert work.assign(client, ISSUE, ["jim", "ann"]) is None
    (sent,) = transport.requests
    assert sent.body == '{"assignees":["jim","ann"]}'


def test_me_is_the_user_the_credential_belongs_to() -> None:
    client, transport = _client({
        "GET /user": [reply(200, '{"login":"jim"}')],
        ASSIGNEES: [reply(201, "{}")],
    })
    assert work.assign(client, ISSUE, ["@me"]) is None
    *_, last = transport.requests
    assert last.body == '{"assignees":["jim"]}'


def test_an_unknown_me_or_a_rejected_assignment_is_refused() -> None:
    client, _ = _client({"GET /user": [reply(401, "{}")]})
    assert isinstance(work.assign(client, ISSUE, ["@me"]), Refused)
    client, _ = _client({"GET /user": [reply(200, "[]")]})
    assert isinstance(work.assign(client, ISSUE, ["@me"]), Refused)
    client, _ = _client({ASSIGNEES: [reply(403, "{}")]})
    assert isinstance(work.assign(client, ISSUE, ["jim"]), Refused)
    client, _ = _client({})
    assert isinstance(work.assign(client, IssueId("x"), ["jim"]), Refused)


def test_a_branch_is_linked_from_the_default_branch_head() -> None:
    made = _data({"createLinkedBranch": {"linkedBranch": {"id": "B"}}})
    client, transport = _client({"graphql": [_head(), made]})
    assert work.link_branch(client, "I_146", "issue/146-x") is None
    *_, last = transport.requests
    body = last.body or ""
    assert '"oid":"abc"' in body
    assert '"name":"issue/146-x"' in body


def test_a_branch_that_cannot_be_linked_is_refused() -> None:
    client, _ = _client({"graphql": [reply(403, "{}")]})
    assert isinstance(work.link_branch(client, "I", "b"), Refused)
    empty = _data({"repository": {"id": "R_1", "defaultBranchRef": None}})
    client, _ = _client({"graphql": [empty]})
    assert isinstance(work.link_branch(client, "I", "b"), Refused)
    client, _ = _client({"graphql": [_head(), reply(403, "{}")]})
    assert isinstance(work.link_branch(client, "I", "b"), Refused)
