from home.core.github.access import Repository, repository_parse
from home.core.github.native import Elsewhere, Here
from home.core.github.routes import (
    address_of,
    address_returned,
    address_route,
    blockers_route,
    issue_native,
    issues_route,
    native_route,
    sub_issue_route,
    sub_issues_route,
)
from home.core.issue.tracking import ReadFailure
from home.core.issue_ids import IssueId

API = "https://api.github.com"

REPO = Repository("owner", "work")


def test_an_issue_id_addresses_the_issue_by_number() -> None:
    assert address_of(IssueId("12")) == 12
    assert address_of(IssueId("0tm7aaaa")) is ReadFailure.INVALID_RESPONSE


def test_a_returned_record_must_be_the_issue_asked_for_and_no_pull_request() -> (
    None
):
    address = 7
    assert address_returned(address, 7, pull_request=False) is None
    assert (
        address_returned(address, 7, pull_request=True)
        is ReadFailure.UNAVAILABLE
    )
    assert (
        address_returned(address, 8, pull_request=False)
        is ReadFailure.IDENTITY_CONFLICT
    )


def test_routes_name_the_repository() -> None:
    assert issues_route(REPO) == "/repos/owner/work/issues"
    assert address_route(5, REPO) == "/repos/owner/work/issues/5"
    assert (
        blockers_route(REPO, 5)
        == "/repos/owner/work/issues/5/dependencies/blocked_by"
    )


def test_a_native_reference_has_its_own_issue_and_sub_issue_routes() -> None:
    other = Elsewhere(Repository("o", "r"), 2)
    assert native_route(REPO, Here(3)) == "/repos/owner/work/issues/3"
    assert native_route(REPO, other) == "/repos/o/r/issues/2"
    assert sub_issues_route(REPO, other) == "/repos/o/r/issues/2/sub_issues"
    assert (
        sub_issue_route(REPO, Here(3)) == "/repos/owner/work/issues/3/sub_issue"
    )


def test_an_issue_url_reads_as_a_native_reference() -> None:
    assert issue_native(REPO, API, f"{API}/repos/owner/work/issues/4") == Here(
        4
    )
    assert issue_native(REPO, API, f"{API}/repos/o/r/issues/4") == Elsewhere(
        Repository("o", "r"), 4
    )


def test_an_issue_url_that_is_no_issue_is_an_invalid_response() -> None:
    for url in (
        f"{API}/repos/o/r/issues/x",
        f"{API}/repos/o/r/pulls/4",
        f"{API}/repos/o/r/s/issues/4",
        f"{API}/repos/o/issues/4",
        f"{API}/repos/../r/issues/4",
        f"{API}/other/o/r/issues/4",
        "elsewhere",
    ):
        assert issue_native(REPO, API, url) is ReadFailure.INVALID_RESPONSE, url


def test_a_repository_parses_for_the_routes() -> None:
    assert repository_parse("owner/work") == REPO
