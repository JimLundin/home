import json
lazy from collections.abc import Mapping, Sequence

from ordered import FrozenList

from home.core.github.access import AccessError, Repositories, Repository
from home.core.github.mapping.read import Reading
from home.core.issue.observation import Deleted, Invalid, Observation
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId, said_from
from home.shell.github import issues
from home.shell.github.client import Client, Response
from home.shell.github.issues import Tracker
from tests.fake_transport import reply
from tests.github_mapping import HERE, OTHER, configured, flow_of, ids
from tests.helpers import no_pause
from tests.scripted_transport import (
    BOARD_ITEMS,
    FAMILY,
    LISTED,
    NUMBERED,
    ScriptedTransport,
    scripted,
)
from tests.shell_tracker import board_page, family, listed, numbered

API = "https://api.github.com"

WORK = Repository("owner", "work")

BOARD = "PVT_work"


NUMBER = "GET /repos/owner/work/issues/7"

REPOSITORY = "GET /repos/owner/work"

COMMENTS = "GET /repos/owner/work/issues/7/comments?per_page=100&page=1"

BLOCKERS = "GET /repos/owner/work/issues/7/dependencies/blocked_by?per_page=100"


def _issue(number: int, identifier: int) -> dict[str, object]:
    return {
        "id": identifier,
        "node_id": "I_test",
        "url": f"{API}/repos/owner/work/issues/{number}",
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


def _moved(location: str) -> Response:
    return reply(301, "{}", location=location)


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
            Client(WORK, transport),
            Client(WORK, transport),
            BOARD,
            reading,
            pause=no_pause,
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


def test_every_page_of_the_listing_is_read_and_a_pull_request_is_no_issue() -> (
    None
):
    tracker, transport = _tracker({
        LISTED: [listed(_issue(7, 901), more=True), listed(_issue(9, 802))],
        NUMBER: [_one(_pull())],
    })
    found = issues.listing(tracker)
    assert isinstance(found, FrozenList)
    assert [str(record.id()) for record in found] == ["7", "9"]
    _, _, second = transport.requests[:3]
    assert '"after":"next"' in (second.body or "")
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE


def test_a_listing_reads_the_board_once_for_every_issue_page() -> None:
    first = {**_issue(7, 901), "node_id": "I_7"}
    second = {**_issue(9, 902), "node_id": "I_9"}
    tracker, transport = _tracker({
        BOARD_ITEMS: [
            board_page({"I_9": {"Status": "Ready"}}, after="more"),
            board_page({"I_7": {"Status": "Active"}}),
        ],
        LISTED: [listed(first, more=True), listed(second)],
    })
    found = issues.listing(tracker)
    assert isinstance(found, FrozenList)
    held = [each.issue() for each in found]
    assert [each.status if each else None for each in held] == [
        "active",
        "ready",
    ]
    board_reads = [
        sent
        for sent in transport.requests
        if "items(first" in (sent.body or "")
    ]
    _, later = board_reads
    assert '"after":"more"' in (later.body or "")
    assert len(transport.requests) == 4


def test_a_redirect_reads_as_unavailable() -> None:
    tracker, _ = _tracker({
        NUMBER: [_moved(f"{API}/repositories/88/issues/7"), reply(301, "{}")]
    })
    for _ in range(2):
        assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE


def test_permission_rate_limits_and_confirmed_deletion_remain_distinct() -> (
    None
):
    error = '{"message":"fixture response"}'
    tracker, _ = _tracker({
        NUMBER: [reply(404, error), reply(410, error)],
        LISTED: [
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
        LISTED: [AccessError.AUTHENTICATION_REFUSED],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.UNAVAILABLE
    assert issues.listing(tracker) is ReadFailure.AUTHENTICATION_REFUSED


def test_a_body_that_is_not_an_issue_is_a_read_failure() -> None:
    tracker, _ = _tracker({
        NUMBER: [reply(200, '{"number":7}')],
        LISTED: [
            _one({
                "data": {"repository": {"issues": {"nodes": [{"number": 7}]}}}
            })
        ],
    })
    assert issues.read(tracker, IssueId("7")) is ReadFailure.INVALID_RESPONSE
    assert issues.listing(tracker) is ReadFailure.UNAVAILABLE


def test_an_unrecognized_native_reason_preserves_the_issue_and_its_diagnostic() -> (
    None
):
    unusual = {
        **_issue(7, 901),
        "state": "closed",
        "state_reason": "future_reason",
    }
    tracker, _ = _tracker({NUMBER: [_one(unusual)]})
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
        "GET /repos/owner/work/issues/146": [_one(_issue(146, 6_663_214_162))]
    })
    observed = _observed(issues.read(tracker, IssueId("146")))
    assert str(observed.id()) == "146"
    assert observed.locator is not None
    assert observed.locator.addresses.get("id") == "6663214162"
    assert observed.locator.url == "https://github.com/owner/work/issues/146"


def test_an_issue_reads_its_assignees() -> None:
    tracker, _ = _tracker({
        "GET /repos/owner/work/issues/146": [
            _one({
                **_issue(146, 6_663_214_162),
                "assignees": [{"login": "jim"}, {"login": "ann"}],
            })
        ]
    })
    issue = _observed(issues.read(tracker, IssueId("146"))).issue()
    assert issue is not None
    assert issue.assignees == FrozenList(("jim", "ann"))


def test_a_sub_issue_reads_its_parent_issue_as_its_parent() -> None:
    sub_issue = {
        **_issue(7, 901),
        "parent_issue_url": f"{API}/repos/owner/work/issues/3",
    }
    tracker, _ = _tracker({NUMBER: [_one(sub_issue)], COMMENTS: [_ok()]})
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert _targets(observed, "parent") == ["3"]
    assert observed.findings == FrozenList()


def test_an_issue_with_blocked_by_dependencies_reads_them_in_blocked_by() -> (
    None
):
    blocked = {
        **_blocked(2),
        "blockers": [
            f"{API}/repos/owner/work/issues/5",
            f"{API}/repos/owner/work/issues/6",
        ],
    }
    tracker, transport = _tracker({LISTED: [listed(blocked)]})
    found = issues.listing(tracker)
    assert isinstance(found, FrozenList)
    assert _targets(next(iter(found)), "blocked_by") == ["5", "6"]
    assert len(transport.requests) == 2


def test_an_issue_with_more_blockers_than_the_page_holds_is_read_alone() -> (
    None
):
    overflowing = {
        **_blocked(2),
        "blockers": [f"{API}/repos/owner/work/issues/5"],
        "blocked_total": 2,
    }
    tracker, _ = _tracker({
        LISTED: [listed(overflowing)],
        NUMBER: [_one(_blocked(2))],
        BLOCKERS: [_ok(_issue(5, 905), _issue(6, 906))],
    })
    found = issues.listing(tracker)
    assert isinstance(found, FrozenList)
    assert _targets(next(iter(found)), "blocked_by") == ["5", "6"]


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
    tracker, _ = _tracker({NUMBER: [_one(sub_issue)], COMMENTS: [_ok()]})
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
    tracker, _ = _tracker({NUMBER: [_one(sub_issue)], COMMENTS: [_ok()]})
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert observed.issue() is not None
    assert _targets(observed, "parent") == []
    assert any(
        "owner/other#3" in finding.message for finding in observed.findings
    )


def test_an_unreadable_comment_list_leaves_the_issue_unannotated() -> None:
    tracker, _ = _tracker({
        NUMBER: [_one(_issue(7, 901))],
        COMMENTS: [reply(500, "{}")],
    })
    observed = _observed(issues.read(tracker, IssueId("7")))
    assert observed.issue() is not None
    assert observed.findings == FrozenList()


def test_current_returns_the_record_beside_its_observation() -> None:
    tracker, transport = _tracker({
        NUMBER: [_one(_issue(7, 901)), reply(410, "{}")]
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


def test_an_issue_and_its_sub_issues_come_back_in_one_query() -> None:
    child = {
        **_issue(8, 908),
        "parent_issue_url": f"{API}/repos/owner/work/issues/7",
    }
    tracker, transport = _tracker({FAMILY: [family(_issue(7, 901), child)]})
    found = issues.family(tracker, IssueId("7"))
    assert isinstance(found, FrozenList)
    assert [str(each.id()) for each in found] == ["7", "8"]
    assert len(transport.requests) == 2


def test_the_family_of_an_issue_github_lacks_is_empty() -> None:
    tracker, _ = _tracker({
        FAMILY: [_one({"data": {"repository": {"issue": None}}})]
    })
    assert issues.family(tracker, IssueId("7")) == FrozenList()


def test_linked_issues_come_back_in_one_query() -> None:
    tracker, transport = _tracker({
        NUMBERED: [numbered(_issue(5, 905), _issue(6, 906))]
    })
    found = issues.numbered(tracker, (IssueId("5"), IssueId("6")))
    assert isinstance(found, FrozenList)
    assert [str(each.id()) for each in found] == ["5", "6"]
    assert len(transport.requests) == 2


def test_no_linked_issues_send_no_query() -> None:
    tracker, transport = _tracker({})
    assert issues.numbered(tracker, ()) == FrozenList()
    assert transport.requests == []
