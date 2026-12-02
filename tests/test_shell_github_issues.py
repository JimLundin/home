import json
from dataclasses import replace
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList

from home.core.github.access import (
    AccessError,
    Repositories,
    Repository,
    TokenKind,
)
from home.core.github.mapping.read import Reading
from home.core.issue.model import Status
from home.core.issue.observation import Deleted, Invalid, Observation
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId, said_from
from home.shell.github import issues
from home.shell.github.client import Client, Response
from home.shell.github.issues import Tracker
from tests.fake_transport import reply
from tests.github_mapping import HERE, OTHER, configured, flow_of, ids
from tests.scripted_transport import ScriptedTransport, scripted

API = "https://api.github.com"

WORK = Repository("owner", "work")

BOARD = "PVT_work"

FIRST = "GET /repos/owner/work/issues?state=all&sort=created&direction=asc&per_page=100&page=1"

SECOND = "GET /repos/owner/work/issues?state=all&sort=created&direction=asc&per_page=100&page=2"

NUMBER = "GET /repos/owner/work/issues/7"

REPOSITORY = "GET /repos/owner/work"

COMMENTS = "GET /repos/owner/work/issues/7/comments?per_page=100&page=1"

BLOCKERS = "GET /repos/owner/work/issues/7/dependencies/blocked_by?per_page=100"

GRAPHQL = "graphql"


def _issue(number: int, identifier: int) -> dict[str, object]:
    return {
        "id": identifier,
        "node_id": "I_test",
        "url": f"{API}/repos/owner/work/issues/{number}",
        "repository_url": f"{API}/repos/owner/work",
        "number": number,
        "state": "open",
        "title": "Native issue",
        "body": "Visible human text",
        "user": {"login": "reader"},
        "labels": [],
        "created_at": "2026-01-01T12:00:00Z",
        "updated_at": "2026-01-02T12:00:00Z",
        "parent_issue_url": None,
        "issue_dependencies_summary": {
            "blocked_by": 0,
            "blocking": 0,
            "total_blocked_by": 0,
            "total_blocking": 0,
        },
    }


def _blocked(total: int) -> dict[str, object]:
    return {
        **_issue(7, 901),
        "issue_dependencies_summary": {
            "total_blocked_by": total,
            "total_blocking": 0,
        },
    }


def _pull() -> dict[str, object]:
    return {**_issue(7, 901), "pull_request": {"url": f"{API}/pulls/7"}}


def _ok(*body: object, **headers: str) -> Response:
    return reply(200, json.dumps(list(body)), **headers)


def _one(body: object, **headers: str) -> Response:
    return reply(200, json.dumps(body), **headers)


def _off_board(count: int = 1) -> Response:
    nodes = tuple({"projectItems": {"nodes": ()}} for _ in range(count))
    return reply(200, json.dumps({"data": {"nodes": nodes}}))


def _moved_to(status: str) -> Response:
    field_value = {
        "name": status,
        "updatedAt": "2026-11-01T10:00:00Z",
        "field": {"name": "Status"},
    }
    item = {"project": {"id": BOARD}, "fieldValues": {"nodes": [field_value]}}
    node = {"projectItems": {"nodes": [item]}}
    return reply(200, json.dumps({"data": {"nodes": [node]}}))


def _moved(location: str) -> Response:
    return reply(301, "{}", location=location)


def _repository(identity: int = 88) -> Response:
    return _one({"id": identity, "name": "work", "full_name": "owner/work"})


def _tracker(
    script: Mapping[str, Sequence[Response | AccessError]],
) -> tuple[Tracker, ScriptedTransport]:
    transport = scripted(script)
    flow = flow_of()
    repositories = (
        Repositories()
        .with_(HERE, WORK)
        .with_(OTHER, Repository("owner", "standards"))
    )
    reading = Reading(flow, configured(flow), ids(), repositories, HERE)
    return (
        Tracker(
            Client(WORK, transport, TokenKind.FINE_GRAINED),
            Client(WORK, transport, TokenKind.CLASSIC),
            BOARD,
            reading,
        ),
        transport,
    )


def _observed(found: Observation | ReadFailure) -> Observation:
    assert isinstance(found, Observation)
    return found


def _targets(observed: Observation, relation: str) -> list[str]:
    issue = observed.issue()
    assert issue is not None
    return [
        said_from(key, HERE) for key in issue.links.get(relation, FrozenList())
    ]


def test_all_issue_pages_are_authenticated_and_pull_requests_are_excluded() -> (
    None
):
    link = f'<{API}/repositories/88/issues?page=2>; rel="next"'
    tracker, _ = _tracker({
        FIRST: [_ok(_pull(), link=link)],
        SECOND: [_ok(_issue(9, 802))],
        GRAPHQL: [_off_board()],
        NUMBER: [_one(_pull())],
    })
    listed = issues.listing(tracker)
    assert isinstance(listed, FrozenList)
    record = next(iter(listed))
    assert str(record.id()) == "9"
    assert record.issue() is not None
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE


def test_redirects_verify_the_destination_and_keep_the_issue_s_number() -> None:
    tracker, _ = _tracker({
        NUMBER: [
            _moved(f"{API}/repositories/88/issues/7"),
            _moved(f"{API}/repositories/88/issues/12"),
            _moved("https://elsewhere.example/repos/owner/work/issues/12"),
            _moved(f"{API}/repos/owner/different/issues/12"),
            _moved(f"{API}/repositories/99/issues/12"),
        ],
        REPOSITORY: [_repository(), _repository(), _repository()],
        "GET /repositories/88/issues/7": [_one(_issue(7, 901))],
        "GET /repositories/88/issues/12": [_one(_issue(12, 901))],
        GRAPHQL: [_off_board(), _off_board()],
        COMMENTS: [_ok()],
    })
    found = _observed(issues.read(tracker, IssueId("7")))
    assert str(found.id()) == "7"
    for _ in range(4):
        assert (
            issues.read(tracker, IssueId("7")) is ReadFailure.IDENTITY_CONFLICT
        )


def test_a_redirect_without_a_location_is_an_invalid_response() -> None:
    tracker, _ = _tracker({NUMBER: [reply(301, "{}")]})
    assert issues.read(tracker, IssueId("7")) is ReadFailure.INVALID_RESPONSE


def test_a_redirect_to_an_unreadable_repository_is_unavailable() -> None:
    tracker, _ = _tracker({
        NUMBER: [_moved(f"{API}/repositories/88/issues/7")],
        REPOSITORY: [_one({"id": 88, "full_name": "owner/other"})],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE


def test_a_repository_without_an_identity_is_unavailable() -> None:
    tracker, _ = _tracker({
        NUMBER: [_moved(f"{API}/repositories/88/issues/7")],
        REPOSITORY: [reply(200, "[]")],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE


def test_permission_rate_limits_and_confirmed_deletion_remain_distinct() -> (
    None
):
    error = '{"message":"fixture response"}'
    tracker, _ = _tracker({
        NUMBER: [reply(404, error), reply(410, error)],
        FIRST: [
            reply(403, error),
            reply(403, error, **{"x-ratelimit-remaining": "0"}),
            reply(403, error, **{"retry-after": "30"}),
            reply(
                403, '{"message":"You have exceeded a secondary rate limit."}'
            ),
            reply(429, error),
            reply(401, error),
        ],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE
    assert isinstance(
        _observed(issues.read(tracker, IssueId("7"))).state, Deleted
    )
    expected = [
        ReadFailure.PERMISSION_DENIED,
        ReadFailure.RATE_LIMITED,
        ReadFailure.RATE_LIMITED,
        ReadFailure.RATE_LIMITED,
        ReadFailure.RATE_LIMITED,
        ReadFailure.AUTHENTICATION_REFUSED,
    ]
    assert [issues.listing(tracker) for _ in expected] == expected


def test_a_failed_request_is_a_read_failure() -> None:
    tracker, _ = _tracker({
        NUMBER: [AccessError.REQUEST_FAILED],
        FIRST: [AccessError.CREDENTIAL_MISSING],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE
    assert issues.listing(tracker) is ReadFailure.CREDENTIAL_MISSING


def test_a_body_that_is_not_an_issue_is_an_invalid_response() -> None:
    tracker, _ = _tracker({
        NUMBER: [reply(200, '{"number":7}')],
        FIRST: [reply(200, '{"number":7}')],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.INVALID_RESPONSE
    assert issues.listing(tracker) is ReadFailure.INVALID_RESPONSE


def test_a_foreign_page_or_mismatched_issue_url_cannot_replace_the_project_snapshot() -> (
    None
):
    listed = _ok(_issue(7, 901))
    wrong_repository = {
        **_issue(7, 901),
        "repository_url": f"{API}/repos/owner/transferred",
    }

    def foreign(link: str) -> Response:
        return replace(listed, headers=reply(200, "", link=link).headers)

    tracker, _ = _tracker({
        FIRST: [
            foreign(
                '<https://elsewhere.example/repos/owner/work/issues?page=2>; rel="next"'
            ),
            foreign(f'<{API}/repos/elsewhere/work/issues?page=2>; rel="next"'),
            foreign(f'<{API}/repos/owner/work/issues?page=1>; rel="next"'),
        ],
        NUMBER: [_one(wrong_repository), _one(_issue(3, 901))],
        GRAPHQL: [_off_board()],
    })
    for _ in range(3):
        assert issues.listing(tracker) is ReadFailure.INVALID_RESPONSE
    for _ in range(2):
        assert (
            issues.read(tracker, IssueId("7")) is ReadFailure.IDENTITY_CONFLICT
        )


def test_an_unrecognized_native_reason_preserves_the_issue_and_its_diagnostic() -> (
    None
):
    unusual = {
        **_issue(7, 901),
        "state": "closed",
        "state_reason": "future_reason",
    }
    tracker, _ = _tracker({NUMBER: [_one(unusual)], GRAPHQL: [_off_board()]})
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert str(observed.id()) == "7"
    assert isinstance(observed.state, Invalid) or observed.findings


def test_only_the_issue_s_number_can_address_an_issue() -> None:
    tracker, transport = _tracker({})
    for alias in ["#7", "07", "+7", "0", "-7", " 7"]:
        assert (
            issues.read(tracker, IssueId(alias)) is ReadFailure.INVALID_RESPONSE
        )
    assert transport.requests == []


def test_an_issue_s_number_is_its_id_and_its_api_id_is_among_its_addresses() -> (
    None
):
    tracker, _ = _tracker({
        "GET /repos/owner/work/issues/146": [_one(_issue(146, 6_663_214_162))],
        GRAPHQL: [_off_board()],
    })
    observed = _observed(issues.read(tracker, IssueId("146")))
    assert str(observed.id()) == "146"
    assert observed.locator is not None
    assert observed.locator.addresses.get("id") == "6663214162"
    assert observed.locator.url == "https://github.com/owner/work/issues/146"


def test_a_sub_issue_reads_its_parent_issue_as_its_parent() -> None:
    sub_issue = {
        **_issue(7, 901),
        "parent_issue_url": f"{API}/repos/owner/work/issues/3",
    }
    tracker, _ = _tracker({
        NUMBER: [_one(sub_issue)],
        GRAPHQL: [_off_board()],
        COMMENTS: [_ok()],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert _targets(observed, "parent") == ["3"]
    assert observed.findings == FrozenList()


def test_an_issue_with_blocked_by_dependencies_reads_them_in_blocked_by() -> (
    None
):
    blocked = _blocked(2)
    tracker, _ = _tracker({
        FIRST: [_ok(blocked)],
        BLOCKERS: [_ok(_issue(5, 905), _issue(6, 906))],
        GRAPHQL: [_off_board()],
    })
    listed = issues.listing(tracker)
    assert isinstance(listed, FrozenList)
    assert _targets(next(iter(listed)), "blocked_by") == ["5", "6"]


def test_blockers_spanning_pages_are_an_invalid_response() -> None:
    blocked = _blocked(2)
    link = f'<{API}/repos/owner/work/issues/7/dependencies/blocked_by?page=2>; rel="next"'
    tracker, _ = _tracker({
        FIRST: [_ok(blocked)],
        BLOCKERS: [_ok(_issue(5, 905), link=link)],
    })
    assert issues.listing(tracker) is ReadFailure.INVALID_RESPONSE


def test_a_footer_relation_reads_beside_the_native_relations() -> None:
    footer = f'```project-data\nschema = 1\n\n[relations]\nblocked_by = [{{ project = "{OTHER}", id = "12" }}]\n```'
    value = {
        **_issue(7, 901),
        "parent_issue_url": f"{API}/repos/owner/work/issues/3",
        "issue_dependencies_summary": {
            "total_blocked_by": 1,
            "total_blocking": 0,
        },
        "body": f"Visible human text\n\n{footer}",
    }
    tracker, _ = _tracker({
        NUMBER: [_one(value)],
        BLOCKERS: [_ok(_issue(5, 905))],
        GRAPHQL: [_off_board()],
        COMMENTS: [_ok()],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert _targets(observed, "parent") == ["3"]
    assert _targets(observed, "blocked_by") == ["5", f"12 in {OTHER}"]


def test_a_sub_issue_whose_parent_is_in_another_tracked_repository_reads_that_project_s_issue_as_its_parent() -> (
    None
):
    sub_issue = {
        **_issue(7, 901),
        "parent_issue_url": f"{API}/repos/Owner/Standards/issues/146",
    }
    tracker, _ = _tracker({
        NUMBER: [_one(sub_issue)],
        GRAPHQL: [_off_board()],
        COMMENTS: [_ok()],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert _targets(observed, "parent") == [f"146 in {OTHER}"]
    assert observed.findings == FrozenList()


def test_a_native_relation_in_a_repository_no_project_tracks_is_reported() -> (
    None
):
    sub_issue = {
        **_issue(7, 901),
        "parent_issue_url": f"{API}/repos/owner/other/issues/3",
    }
    tracker, _ = _tracker({
        NUMBER: [_one(sub_issue)],
        GRAPHQL: [_off_board()],
        COMMENTS: [_ok()],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert observed.issue() is not None
    assert _targets(observed, "parent") == []
    assert any(
        "owner/other#3" in finding.message for finding in observed.findings
    )


def test_an_unreadable_comment_list_leaves_the_issue_unannotated() -> None:
    tracker, _ = _tracker({
        NUMBER: [_one(_issue(7, 901))],
        GRAPHQL: [_off_board()],
        COMMENTS: [reply(500, "{}")],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert observed.issue() is not None
    assert observed.findings == FrozenList()


def test_current_returns_the_record_beside_its_observation() -> None:
    tracker, transport = _tracker({
        NUMBER: [_one(_issue(7, 901)), reply(410, "{}")],
        GRAPHQL: [_off_board()],
    })
    found = issues.current(tracker, IssueId("7"))
    assert not isinstance(found, ReadFailure)
    record, observed = found
    assert str(record.id) == "7"
    assert str(observed.id()) == "7"
    assert issues.current(tracker, IssueId("7")) is ReadFailure.DELETED
    assert all(
        not sent.route.endswith("/comments") for sent in transport.requests
    )


def test_a_status_moved_on_the_board_is_the_unlogged_entry() -> None:
    tracker, _ = _tracker({
        NUMBER: [_one(_issue(7, 901)), _one(_issue(7, 901))],
        GRAPHQL: [_moved_to("ready"), _off_board()],
        COMMENTS: [_ok(), _ok()],
    })
    moved = issues.unlogged(tracker, IssueId("7"))
    assert moved is not None
    assert not isinstance(moved, ReadFailure)
    assert isinstance(moved.event, Status)
    assert issues.unlogged(tracker, IssueId("7")) is None


def test_a_deleted_issue_has_no_unlogged_entry() -> None:
    tracker, _ = _tracker({NUMBER: [reply(410, "{}")]})
    assert issues.unlogged(tracker, IssueId("7")) is None
    assert issues.unlogged(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE
